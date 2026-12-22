from anyio import fail_after, from_thread
from fastapi import HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.auth import Identity
from app.core.identity import UserSession, utc_now
from app.integrations.ollama import OllamaFailure
from app.modules.ai_agent.contracts import StudentAgentContracts
from app.modules.ai_agent.learning import learning_context
from app.modules.ai_agent.misconception_classifier import classifier
from app.modules.ai_agent.models import Conversation, Turn
from app.modules.ai_agent.policy import resolve_policy
from app.modules.ai_agent.provider import (
    HistoryTurn, INLINE_CITATION, OFFICIAL_DETAILS_REPLY, StudentPrompt, StudentProvider, StudentReply, official_details,
)
from app.modules.ai_agent.retrieval import retrieve, sources_current
from app.modules.ai_agent.schemas import CheckQuestionView, MessageInput, TurnView
from app.modules.ai_agent.service import active_agent
from app.modules.ai_agent.subnet_facts import check_reply, mentioned_values, strip_fact_mentions, subnet_facts
from app.modules.lecturer.policy_schemas import Activity, Assistance


# Activities where a check question may follow a chat message. Graded work and protected
# assessments are excluded, whatever the assistance level.
CHECK_ACTIVITIES = frozenset({Activity.LECTURE_REVISION, Activity.PRACTICE_QUIZZES, Activity.POST_ASSESSMENT_REVIEW})


# How many earlier turns of the conversation count as "already said" for a check question.
CHECK_HISTORY_TURNS = 50


def suspected_code(contracts: StudentAgentContracts, activity: Activity, message: str) -> str | None:
    """The misconception code the classifier confidently suspects in this message, or None.

    The suspicion stays in memory for this response only. It is never stored, logged or shown to a lecturer.
    """
    if activity not in CHECK_ACTIVITIES or contracts.check_question is None or official_details(message):
        return None
    diagnosis = classifier().diagnose(message)
    return diagnosis.code if diagnosis else None


def conversation_values(db: Session, conversation_id: str, *texts: str) -> frozenset[str]:
    """Numeric values in these texts and in the conversation's earlier messages and replies."""
    earlier = db.scalars(select(Turn).where(Turn.conversation_id == conversation_id)
                         .order_by(Turn.id.desc()).limit(CHECK_HISTORY_TURNS)).all()
    return mentioned_values(*texts, *(turn.question for turn in earlier),
                            *((turn.reply or {}).get("answer") for turn in earlier))


def check_question(db: Session, contracts: StudentAgentContracts, enrollment, code: str | None,
                   mentioned: frozenset[str] = frozenset()) -> CheckQuestionView | None:
    """One unanswered practice question for a suspected code that does not repeat what the chat said."""
    if code is None:
        return None
    question = contracts.check_question(db, enrollment, code, mentioned)
    if question is None:
        return None
    return CheckQuestionView(question_id=question.question_id, prompt=question.prompt, options=list(question.options))


def owned_conversation(db: Session, agent_id: str, conversation_id: str) -> Conversation:
    item = db.scalar(select(Conversation).where(Conversation.id == conversation_id,
                                               Conversation.agent_id == agent_id))
    if item is None:
        raise HTTPException(404, "Conversation not found.")
    return item


def turn_view(db, course, enrollment, contracts, turn: Turn, context, policy) -> TurnView:
    visible = (
        turn.activity == context.activity and turn.context_revision == context.revision
        and turn.policy_revision == policy.revision
        and sources_current(db, course, enrollment, contracts, turn.source_refs)
    )
    reply = StudentReply.model_validate(turn.reply) if visible else None
    citations = [ref for ref in turn.source_refs if reply and ref["id"] in reply.citation_ids]
    basis = None
    if reply:
        if reply.provenance == "deterministic":
            basis = "guidance"
        elif citations:
            basis = "mixed" if reply.insufficient_evidence else "course_sources"
        else:
            basis = "general_knowledge"
    return TurnView(id=turn.id, question=turn.question, reply=reply, citations=citations,
                    knowledge_basis=basis, created_at=turn.created_at)


async def generate(provider: StudentProvider, prompt: StudentPrompt, timeout: float) -> StudentReply:
    with fail_after(timeout):
        return StudentReply.model_validate(await provider.respond(prompt))


def require_current_session(db: Session, student_id: str, session_key: str) -> None:
    session = db.scalar(select(UserSession.token_hash).where(
        UserSession.token_hash == session_key, UserSession.user_id == student_id, UserSession.expires_at > utc_now(),
    ))
    if session is None:
        raise HTTPException(401, "Sign in to continue.")


def send_message(db: Session, request: Request, student: Identity, course_id: str,
                 conversation_id: str, body: MessageInput) -> TurnView:
    student_id, session_key = student.user.id, student.session.token_hash
    contracts: StudentAgentContracts = request.app.state.student_contracts
    agent, enrollment, course = active_agent(db, student_id, course_id)
    conversation = owned_conversation(db, agent.id, conversation_id)
    enrollment_revision = enrollment.updated_at
    context_id, revision, agent_id = conversation.context_id, conversation.revision, agent.id
    context, policy = resolve_policy(db, enrollment, course, contracts, context_id)
    policy_revision = policy.revision
    previous = db.scalar(select(Turn).where(Turn.conversation_id == conversation_id,
                                           Turn.request_id == str(body.request_id)))
    if previous is not None:
        if previous.question != body.message:
            raise HTTPException(409, "This request ID belongs to a different message.")
        return turn_view(db, course, enrollment, contracts, previous, context, policy)

    refs, personalization = [], None
    suspected = suspected_code(contracts, context.activity, body.message)
    if official_details(body.message):
        reply = StudentReply(answer=OFFICIAL_DETAILS_REPLY, insufficient_evidence=True, provenance="deterministic")
    elif policy.effective.level == Assistance.CONCEPTUAL:
        reply = StudentReply(answer="Identify the underlying concept and describe it in your own words before applying it.",
                             insufficient_evidence=True, provenance="deterministic")
    elif policy.effective.level == Assistance.HINTS:
        reply = StudentReply(answer="Write down what is given and identify the first step you can justify from your course notes.",
                             insufficient_evidence=True, provenance="deterministic")
    else:
        provider = request.app.state.student_provider
        if provider is None:
            raise HTTPException(503, "The student AI provider is unavailable.")
        recent = db.scalars(select(Turn).where(
            Turn.conversation_id == conversation_id, Turn.activity == context.activity,
            Turn.context_revision == context.revision, Turn.policy_revision == policy_revision,
        ).order_by(Turn.id.desc()).limit(3)).all()
        history, dependencies = [], {}
        for turn in recent:
            if official_details(turn.question) or not sources_current(db, course, enrollment, contracts, turn.source_refs):
                continue
            historical_refs = {ref["id"]: ref for ref in turn.source_refs}
            if len(dependencies.keys() | historical_refs.keys()) > 24:
                continue
            dependencies.update(historical_refs)
            previous_reply = StudentReply.model_validate(turn.reply)
            history.append(HistoryTurn(question=turn.question[:500], answer=previous_reply.answer[:700]))
        sources = retrieve(db, course, enrollment, contracts, request.app.state.material_storage,
                           body.message)
        refs = list((dependencies | {
            item.evidence.id: item.evidence.model_dump(exclude={"excerpt"}) | {"revision": item.revision}
            for item in sources
        }).values())
        personalization = learning_context(db, agent_id, course_id, body.message)
        preference, signals = personalization
        # Subnet values come from the ipaddress module, never from the model.
        facts = subnet_facts(body.message, previous=history[0].question if history else None)
        prompt = StudentPrompt(course_id=course_id, question=body.message,
                               sources=tuple(item.evidence for item in sources), history=tuple(reversed(history)),
                               preference=preference, learning_signals=signals, computed_facts=facts.lines())
        timeout = request.app.state.settings.ollama_timeout_seconds
        db.rollback()
        try:
            reply = from_thread.run(generate, provider, prompt, timeout)
        except (OllamaFailure, TimeoutError, ValidationError) as exc:
            code = 429 if isinstance(exc, OllamaFailure) and exc.code == "busy" else 503
            # OllamaFailure messages are fixed, user-safe texts, such as "Ollama is offline. Start Ollama…".
            detail = str(exc) if isinstance(exc, OllamaFailure) else "The student AI provider could not return a validated answer."
            if not facts and check_question(db, contracts, enrollment, suspected,
                                            conversation_values(db, conversation_id, body.message)) is None:
                raise HTTPException(code, detail) from None
            # Computed facts and a check question need no model, so the student still gets them.
            note = f"The tutor model is unavailable right now. {detail}"
            reply = StudentReply(answer=" ".join(filter(None, (note, facts.fallback() if facts else ""))),
                                 insufficient_evidence=True, provenance="deterministic")
        if reply.provenance != "deterministic" and facts and check_reply(reply.answer, facts):
            # Retry once with a correction. A second contradiction, or a failed retry, gets the computed answer.
            try:
                reply = from_thread.run(generate, provider, prompt.model_copy(update={"fact_retry": True}), timeout)
            except (OllamaFailure, TimeoutError, ValidationError):
                reply = None
            if reply is None or check_reply(reply.answer, facts):
                reply = StudentReply(answer=facts.fallback(), insufficient_evidence=True, provenance="deterministic")
        if facts:
            reply = reply.model_copy(update={"answer": strip_fact_mentions(reply.answer)})
        if INLINE_CITATION.search(reply.answer) or not set(reply.citation_ids) <= {item.evidence.id for item in sources}:
            raise HTTPException(503, "The student AI provider returned unverified citations.")
        if official_details(reply.answer):
            reply = StudentReply(answer=OFFICIAL_DETAILS_REPLY, insufficient_evidence=True, provenance="deterministic")
        elif not reply.citation_ids:
            # Keep the public flag meaning "no verified course evidence". The
            # model can answer general questions without using it as a refusal.
            reply = reply.model_copy(update={"insufficient_evidence": True})

    # Chosen after the reply, so the check never asks what the reply or the conversation already said.
    check = check_question(db, contracts, enrollment, suspected,
                           conversation_values(db, conversation_id, body.message, reply.answer))

    # Serialize sends and fail a stale send before disclosing or saving its reply.
    row = db.execute(update(Conversation).where(
        Conversation.id == conversation_id, Conversation.agent_id == agent_id, Conversation.revision == revision,
    ).values(revision=revision + 1)).rowcount
    if not row:
        raise HTTPException(409, "The conversation changed. Refresh and retry.")
    agent, enrollment, course = active_agent(db, student_id, course_id)
    require_current_session(db, student_id, session_key)
    latest, current_policy = resolve_policy(db, enrollment, course, contracts, context_id)
    if (enrollment.updated_at != enrollment_revision or latest != context
            or current_policy.revision != policy_revision
            or current_policy.effective.level != policy.effective.level
            or not sources_current(db, course, enrollment, contracts, refs)
            or (personalization is not None
                and personalization != learning_context(db, agent_id, course_id, body.message))):
        raise HTTPException(409, "Course context changed. Retry the message.")
    turn = Turn(conversation_id=conversation_id, request_id=str(body.request_id), question=body.message,
                reply=reply.model_dump(mode="json"), activity=context.activity, context_revision=context.revision,
                policy_revision=policy_revision, source_refs=refs)
    db.add(turn)
    db.flush()
    result = turn_view(db, course, enrollment, contracts, turn, latest, current_policy)
    db.commit()
    if check is not None and result.reply is not None:
        result = result.model_copy(update={"check": check})
    return result
