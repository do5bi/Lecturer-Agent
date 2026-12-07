import re
from typing import Annotated
from uuid import UUID

from anyio import from_thread
from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy import select

from app.core.database import DbSession
from app.integrations.ollama import OllamaFailure
from app.modules.ai_agent.dependencies import Student, StudentWrite
from app.modules.ai_agent.conversations import generate, owned_conversation, require_current_session, send_message, turn_view
from app.modules.ai_agent.learning import (
    detected_misconceptions, erase_observation, lock_agent, observations, plan_inputs,
    plan_view, preferences, save_preferences,
)
from app.modules.ai_agent.models import Conversation, LearningPlan, Observation, Turn
from app.modules.ai_agent.policy import resolve_policy
from app.modules.ai_agent.provider import Evidence, INLINE_CITATION, StudentPrompt, official_details
from app.modules.ai_agent.retrieval import citation_evidence
from app.modules.ai_agent.schemas import (
    ConversationInput, ConversationPage, ConversationView, MemoryView, MessageInput, ObservationView,
    PlanInput, PlanView, PreferenceView, StudentAgentStatus, TurnPage, TurnView,
)
from app.modules.ai_agent.service import active_agent, agent_status, provision_agent
from app.modules.lecturer.policy_schemas import Activity, Assistance


router = APIRouter(prefix="/student/courses/{course_id}/agent", tags=["student-agent"])


@router.get("", response_model=StudentAgentStatus)
def get_agent(course_id: UUID, db: DbSession, student: Student) -> StudentAgentStatus:
    return agent_status(db, student.user.id, str(course_id))


@router.put("", response_model=StudentAgentStatus)
def put_agent(course_id: UUID, db: DbSession, student: StudentWrite) -> StudentAgentStatus:
    return provision_agent(db, student.user.id, str(course_id))


@router.get("/conversations", response_model=ConversationPage)
def list_conversations(course_id: UUID, db: DbSession, student: Student,
                       after: UUID | None = None) -> ConversationPage:
    agent, _, _ = active_agent(db, student.user.id, str(course_id))
    query = select(Conversation).where(Conversation.agent_id == agent.id)
    if after:
        query = query.where(Conversation.id > str(after))
    rows = db.scalars(query.order_by(Conversation.id).limit(51)).all()
    return ConversationPage(items=[ConversationView.model_validate(row) for row in rows[:50]],
                            next_after=rows[49].id if len(rows) > 50 else None)


@router.post("/conversations", response_model=ConversationView, status_code=201)
def create_conversation(course_id: UUID, body: ConversationInput, request: Request,
                        db: DbSession, student: StudentWrite) -> ConversationView:
    agent, enrollment, course = active_agent(db, student.user.id, str(course_id))
    lock_agent(db, agent.id)
    agent, enrollment, course = active_agent(db, student.user.id, str(course_id))
    context_id = str(body.context_id) if body.context_id else None
    resolve_policy(db, enrollment, course, request.app.state.student_contracts, context_id)
    item = Conversation(agent_id=agent.id, title=body.title, context_id=context_id)
    db.add(item)
    db.flush()
    result = ConversationView.model_validate(item)
    db.commit()
    return result


@router.get("/conversations/{conversation_id}", response_model=TurnPage)
def get_conversation(course_id: UUID, conversation_id: UUID, request: Request, db: DbSession,
                     student: Student, before: Annotated[int | None, Query(ge=1)] = None) -> TurnPage:
    agent, enrollment, course = active_agent(db, student.user.id, str(course_id))
    item = owned_conversation(db, agent.id, str(conversation_id))
    contracts = request.app.state.student_contracts
    context, policy = resolve_policy(db, enrollment, course, contracts, item.context_id)
    query = select(Turn).where(Turn.conversation_id == item.id)
    if before:
        query = query.where(Turn.id < before)
    rows = db.scalars(query.order_by(Turn.id.desc()).limit(21)).all()
    return TurnPage(items=[turn_view(db, course, enrollment, contracts, row, context, policy) for row in rows[:20]],
                    next_before=rows[19].id if len(rows) > 20 else None)


@router.get("/conversations/{conversation_id}/turns/{turn_id}/citations/{source_id}", response_model=Evidence)
def get_citation(course_id: UUID, conversation_id: UUID, turn_id: Annotated[int, Path(ge=1)],
                 source_id: Annotated[str, Path(max_length=100)], request: Request, db: DbSession,
                 student: Student) -> Evidence:
    agent, enrollment, course = active_agent(db, student.user.id, str(course_id))
    item = owned_conversation(db, agent.id, str(conversation_id))
    contracts = request.app.state.student_contracts
    context, policy = resolve_policy(db, enrollment, course, contracts, item.context_id)
    turn = db.scalar(select(Turn).where(Turn.conversation_id == item.id, Turn.id == turn_id))
    if turn:
        view = turn_view(db, course, enrollment, contracts, turn, context, policy)
        if any(citation.id == source_id for citation in view.citations):
            ref = next(ref for ref in turn.source_refs if ref["id"] == source_id)
            result = citation_evidence(db, course, enrollment, contracts, request.app.state.material_storage, ref)
            if result:
                active_agent(db, student.user.id, str(course_id))
                latest, current_policy = resolve_policy(db, enrollment, course, contracts, item.context_id)
                if latest == context and current_policy.revision == policy.revision and turn_view(
                    db, course, enrollment, contracts, turn, latest, current_policy,
                ).reply is not None:
                    return result
    raise HTTPException(404, "Citation not available.")


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(course_id: UUID, conversation_id: UUID, db: DbSession, student: StudentWrite) -> Response:
    agent, _, _ = active_agent(db, student.user.id, str(course_id))
    lock_agent(db, agent.id)
    active_agent(db, student.user.id, str(course_id))
    db.delete(owned_conversation(db, agent.id, str(conversation_id)))
    db.commit()
    return Response(status_code=204)


@router.post("/conversations/{conversation_id}/messages", response_model=TurnView)
def post_message(course_id: UUID, conversation_id: UUID, body: MessageInput, request: Request,
                 db: DbSession, student: StudentWrite) -> TurnView:
    return send_message(db, request, student, str(course_id), str(conversation_id), body)


@router.get("/preferences", response_model=PreferenceView)
def get_preferences(course_id: UUID, db: DbSession, student: Student) -> PreferenceView:
    agent, _, _ = active_agent(db, student.user.id, str(course_id))
    return preferences(db, agent.id)


@router.put("/preferences", response_model=PreferenceView)
def put_preferences(course_id: UUID, body: PreferenceView, db: DbSession, student: StudentWrite) -> PreferenceView:
    agent, _, _ = active_agent(db, student.user.id, str(course_id))
    result = save_preferences(db, agent.id, body)
    active_agent(db, student.user.id, str(course_id))
    db.commit()
    return result


@router.get("/memory", response_model=MemoryView)
def get_memory(course_id: UUID, db: DbSession, student: Student,
               before: Annotated[int | None, Query(ge=1)] = None) -> MemoryView:
    agent, _, _ = active_agent(db, student.user.id, str(course_id))
    query = observations(db, agent.id, str(course_id)).order_by(Observation.id.desc())
    rows = db.scalars((query.where(Observation.id < before) if before else query).limit(301)).all()
    recent = db.scalars(query.limit(300)).all() if before else rows[:300]
    return MemoryView(observations=[ObservationView.model_validate(row) for row in rows[:50]],
                      misconceptions=detected_misconceptions(recent),
                      next_before=rows[49].id if len(rows) > 50 else None)


@router.delete("/memory/{observation_id}", status_code=204)
def delete_memory(course_id: UUID, observation_id: int, db: DbSession, student: StudentWrite) -> Response:
    agent, _, _ = active_agent(db, student.user.id, str(course_id))
    erase_observation(db, agent.id, observation_id)
    active_agent(db, student.user.id, str(course_id))
    db.commit()
    return Response(status_code=204)


def plan_scope(db, course_id, student, request, context_id):
    agent, enrollment, course = active_agent(db, student.user.id, str(course_id))
    contracts = request.app.state.student_contracts
    context, policy = resolve_policy(db, enrollment, course, contracts, str(context_id) if context_id else None)
    if policy.effective.level != Assistance.FULL or context.activity not in {
        Activity.LECTURE_REVISION, Activity.PRACTICE_QUIZZES,
    }:
        raise HTTPException(403, "Practice plans require full assistance in a verified study activity.")
    return agent, enrollment, course, contracts, context, policy


@router.get("/plans", response_model=list[PlanView])
def get_plans(course_id: UUID, request: Request, db: DbSession, student: Student,
              context_id: UUID | None = None) -> list[PlanView]:
    agent, enrollment, _, contracts, context, policy = plan_scope(db, course_id, student, request, context_id)
    plans = db.scalars(select(LearningPlan).where(
        LearningPlan.agent_id == agent.id, LearningPlan.context_id == (str(context_id) if context_id else None),
        LearningPlan.context_revision == context.revision, LearningPlan.policy_revision == policy.revision,
        LearningPlan.stale.is_(False),
    ).order_by(LearningPlan.id.desc()).limit(20)).all()
    return [plan_view(db, plan, enrollment, contracts) for plan in plans]


def generate_activities(request: Request, prompt: StudentPrompt) -> list[str]:
    provider = request.app.state.student_provider
    if provider is None:
        return []
    try:
        reply = from_thread.run(generate, provider, prompt, request.app.state.settings.ollama_timeout_seconds)
    except (OllamaFailure, TimeoutError, ValidationError):
        return []
    if reply.citation_ids or INLINE_CITATION.search(reply.answer) or official_details(reply.answer):
        return []
    activities = []
    for index, line in enumerate(reply.answer.splitlines(), 1):
        match = re.fullmatch(rf"{index}\. (\S.{{0,299}})", line.strip())
        if not match:
            return []
        activities.append(match[1])
    return activities if len(activities) == len(prompt.practice_targets) else []


@router.post("/plans", response_model=PlanView, status_code=201)
def post_plan(course_id: UUID, body: PlanInput, request: Request, db: DbSession, student: StudentWrite) -> PlanView:
    agent, enrollment, course, _, context, policy = plan_scope(db, course_id, student, request, body.context_id)
    agent_id, enrollment_revision = agent.id, enrollment.updated_at
    student_id, session_key = student.user.id, student.session.token_hash
    policy_revision = policy.revision
    inputs = plan_inputs(db, agent_id, course.id)
    items, targets, preference = inputs
    prompt = StudentPrompt(course_id=str(course_id), question="Create personalized practice activities.",
                           sources=(), history=(), preference=preference, practice_targets=targets)
    db.rollback()
    activities = generate_activities(request, prompt)
    lock_agent(db, agent_id)
    require_current_session(db, student_id, session_key)
    agent, enrollment, course, contracts, latest, current_policy = plan_scope(db, course_id, student, request,
                                                                              body.context_id)
    if (agent.id != agent_id or enrollment.updated_at != enrollment_revision or latest != context
            or current_policy.revision != policy_revision or inputs != plan_inputs(db, agent_id, course.id)):
        raise HTTPException(409, "Course or learning context changed. Retry the plan.")
    for item, activity in zip(items, activities):
        item.update(activity=activity, activity_basis="ai_assisted")
    plan = LearningPlan(agent_id=agent_id, context_id=str(body.context_id) if body.context_id else None,
                        context_revision=context.revision, policy_revision=policy_revision, items=items)
    db.add(plan)
    db.flush()
    result = plan_view(db, plan, enrollment, contracts)
    db.commit()
    return result
