from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.ai_agent.contracts import ActivityContext, StudentAgentContracts
from app.modules.ai_agent.insights import analytics_snapshot, lecturer_insights
from app.modules.ai_agent.learning import VerifiedAttempt, record_verified_attempt
from app.modules.ai_agent.models import Turn
from app.modules.ai_agent.provider import MockStudentProvider, StudentReply
from app.modules.lecturer.course_models import LearningObjective
from app.modules.lecturer.material_validation import MIME_TYPES
from app.modules.lecturer.policy_schemas import Activity
from test_courses import create_course, login, store, test_hash
from test_lecturer_agent import docx
from test_materials import upload
from test_student_agent import course_agent_path


class RecordingProvider(MockStudentProvider):
    def __init__(self):
        self.prompts = []
        self.result = None
        self.before_reply = None

    async def respond(self, prompt):
        self.prompts.append(prompt)
        if self.before_reply:
            self.before_reply()
        return self.result or await super().respond(prompt)


@pytest.fixture
def workspace(store, tmp_path):
    settings, engine = store
    settings = settings.model_copy(update={"ai_provider": "disabled", "material_storage_dir": tmp_path / "materials"})
    context_ids = {activity: str(uuid4()) for activity in Activity}
    granted = set()
    provider = RecordingProvider()
    course_scope = {}

    def resolve(db, enrollment, context_id):
        if enrollment.course_id != course_scope.get("id"):
            return None
        return next((ActivityContext(activity, "r1") for activity, key in context_ids.items()
                     if key == context_id), None)

    contracts = StudentAgentContracts(resolve_activity=resolve, material_grants=lambda db, enrollment: granted)
    app = create_app(settings, student_provider=provider, student_contracts=contracts)
    with TestClient(app) as owner, TestClient(app) as student:
        lecturer_headers = login(owner)
        student_headers = login(student, "student@example.test")
        student_id = student.get("/api/v1/auth/session").json()["user"]["id"]
        course = create_course(owner, lecturer_headers, description="Routing uses destination prefixes.")
        course_scope["id"] = course["id"]
        enroll = owner.post("/api/v1/enrollments", headers=lecturer_headers,
                            json={"course_id": course["id"], "student_id": student_id})
        assert enroll.status_code == 201
        path = course_agent_path(course["id"])
        assert student.put(path, headers=student_headers).status_code == 200
        yield (owner, lecturer_headers, student, student_headers, course, path, context_ids, provider,
               granted, engine, enroll.json()["id"], student_id)


def test_chat_policy_citations_replay_and_revocation(workspace):
    owner, lecturer, student, headers, course, path, contexts, provider, grants, engine, enrollment, _ = workspace
    conversations = path + "/conversations"
    assert student.post(conversations, headers=headers, json={"context_id": str(uuid4())}).status_code == 403
    assert student.post(conversations, headers=headers,
                        json={"activity": "lecture_revision"}).status_code == 422
    for activity in (Activity.OFFICIAL_QUIZZES, Activity.MIDTERM_EXAMINATIONS, Activity.FINAL_EXAMINATIONS):
        response = student.post(conversations, headers=headers, json={"context_id": contexts[activity]})
        assert response.status_code == 403
    assert not provider.prompts

    material = upload(owner, lecturer, course, file=("kestrel.docx", docx("Kestrels select the longest matching prefix."), MIME_TYPES["docx"])).json()
    revision = student.post(conversations, headers=headers, json={"context_id": contexts[Activity.LECTURE_REVISION]})
    assert revision.status_code == 201, revision.text
    thread = conversations + "/" + revision.json()["id"]
    payload = {"request_id": str(uuid4()), "message": "What do kestrels select?"}
    result = student.post(thread + "/messages", json=payload, headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["reply"]["insufficient_evidence"]
    assert not provider.prompts[-1].sources
    assert result.json()["knowledge_basis"] == "general_knowledge"

    grants.add(material["id"])
    payload["request_id"] = str(uuid4())
    result = student.post(thread + "/messages", json=payload, headers=headers)
    assert result.status_code == 200, result.text
    answer = result.json()
    assert answer["reply"]["answer"] == "Kestrels select the longest matching prefix."
    assert answer["citations"][0]["id"].startswith("material:")
    assert answer["reply"]["provenance"] == "demo"
    citation_path = f'{thread}/turns/{answer["id"]}/citations/{answer["citations"][0]["id"]}'
    citation = student.get(citation_path)
    assert citation.status_code == 200
    assert citation.json()["excerpt"] == "Kestrels select the longest matching prefix."
    assert student.post(thread + "/messages", json=payload, headers=headers).json() == answer
    assert len(provider.prompts) == 2
    assert student.post(thread + "/messages", json=payload | {"message": "Changed"}, headers=headers).status_code == 409
    assert owner.get(thread).status_code == 403

    grants.clear()
    assert student.get(citation_path).status_code == 404
    history = student.get(thread).json()["items"]
    assert history[0]["reply"] is None and history[0]["citations"] == []
    assert "Kestrels select" not in student.get(thread).text

    assert owner.post(f"/api/v1/enrollments/{enrollment}/remove", headers=lecturer).status_code == 200
    assert student.get(thread).status_code == 404
    assert owner.post(f"/api/v1/enrollments/{enrollment}/restore", headers=lecturer).status_code == 200
    assert len(student.get(thread).json()["items"]) == 2
    assert student.delete(thread, headers=headers).status_code == 204
    with Session(engine) as db:
        assert db.scalars(select(Turn)).all() == []


@pytest.mark.parametrize(("activity", "level"), [
    (Activity.INDIVIDUAL_ASSIGNMENTS, "guided_hints"),
    (Activity.GROUP_PROJECTS, "conceptual_guidance"),
])
def test_limited_policy_uses_bounded_guidance(workspace, activity, level):
    owner, lecturer, student, headers, course, path, contexts, provider, *_ = workspace
    policy = f"/api/v1/academic-policies/{course['id']}/{activity}"
    assert owner.put(policy, headers=lecturer, json={"level": level, "revision": 0, "confirmed": True}).status_code == 200
    context = {"context_id": contexts[activity]}
    item = student.post(path + "/conversations", headers=headers, json=context)
    assert item.status_code == 201
    thread = path + "/conversations/" + item.json()["id"]
    result = student.post(thread + "/messages", headers=headers,
                          json={"request_id": str(uuid4()), "message": "Give the whole routing solution."})
    assert result.status_code == 200
    assert result.json()["reply"]["provenance"] == "deterministic"
    assert student.post(path + "/plans", headers=headers, json=context).status_code == 403
    assert not provider.prompts


def test_unverified_provider_output_and_revocation_during_generation(workspace):
    owner, lecturer, student, headers, course, path, contexts, provider, grants, engine, *_ = workspace
    material = upload(owner, lecturer, course, file=("kestrel.docx", docx("Kestrel tokens explain the term."), MIME_TYPES["docx"])).json()
    grants.add(material["id"])
    item = student.post(path + "/conversations", headers=headers,
                        json={"context_id": contexts[Activity.LECTURE_REVISION]}).json()
    thread = path + "/conversations/" + item["id"]
    payload = {"request_id": str(uuid4()), "message": "What are kestrel tokens?"}
    provider.result = StudentReply(answer="Bogus", citation_ids=("invented",),
                                   insufficient_evidence=False, provenance="provider_output")
    assert student.post(thread + "/messages", headers=headers, json=payload).status_code == 503
    provider.result = None
    provider.before_reply = grants.clear
    assert student.post(thread + "/messages", headers=headers, json=payload).status_code == 409
    with Session(engine) as db:
        assert db.scalars(select(Turn)).all() == []


def test_memory_plans_and_consented_cross_module_reads(workspace):
    owner, _, student, headers, course, path, contexts, _, _, engine, _, student_id = workspace
    lecturer_id = owner.get("/api/v1/auth/session").json()["user"]["id"]
    with Session(engine) as db:
        objective = LearningObjective(course_id=course["id"], text="Explain how routing uses prefixes.")
        db.add(objective)
        db.commit()
        objective_id = objective.id

    def attempt(offset, outcome="incorrect"):
        return VerifiedAttempt(attempt_id=uuid4(), objective_id=objective_id, outcome=outcome,
                               misconception_code="prefix_confusion" if outcome == "incorrect" else None,
                               observed_at=datetime.now(UTC) - timedelta(days=2, minutes=-offset), provenance="live")

    def record(value):
        with Session(engine) as db:
            result = record_verified_attempt(db, student_id, course["id"], "student_learning", value)
            db.commit()
            return result

    first, second = attempt(1), attempt(2)
    first_id = record(first)
    assert record(first) == first_id
    assert student.get(path + "/memory").json()["misconceptions"] == []
    second_id = record(second)
    memory = student.get(path + "/memory").json()
    assert memory["misconceptions"][0]["evidence_ids"] == [first_id, second_id]
    context = {"context_id": contexts[Activity.LECTURE_REVISION]}
    plan = student.post(path + "/plans", headers=headers, json=context)
    assert plan.status_code == 201, plan.text
    assert plan.json()["items"][0]["difficulty"] == "foundational"
    followup = attempt(3, "correct").model_copy(update={
        "observed_at": datetime.now(UTC), "practice_plan_id": plan.json()["id"],
    })
    assert record(followup)
    resolved = student.get(path + "/memory").json()["misconceptions"][0]
    assert resolved["state"] == "resolved"
    assert resolved["practice_plan_id"] == plan.json()["id"]
    assert student.get(path + "/plans", params=context).json() == []
    assert record(attempt(4, "correct"))
    assert student.post(path + "/plans", headers=headers, json=context).json()["items"][0]["difficulty"] == "challenge"

    with Session(engine) as db:
        assert lecturer_insights(db, lecturer_id, course["id"]) == []
        assert analytics_snapshot(db, lecturer_id, course["id"]) == []
        other_id = db.scalar(select(User.id).where(User.email == "second@example.test"))
        with pytest.raises(HTTPException) as error:
            analytics_snapshot(db, other_id, course["id"])
        assert error.value.status_code == 404

    assert student.put(path + "/preferences", headers=headers, json={
        "study_style": "examples", "collect_memory": True, "share_lecturer": True, "share_analytics": True,
    }).status_code == 200
    with Session(engine) as db:
        before = analytics_snapshot(db, lecturer_id, course["id"])
        assert len(before) == 4
        assert lecturer_insights(db, lecturer_id, course["id"])[0].misconceptions[0].state == "resolved"
        assert "attempt_id" not in before[0].model_dump()

    assert student.delete(f"{path}/memory/{second_id}", headers=headers).status_code == 204
    assert record(second) is None
    assert student.get(path + "/memory").json()["misconceptions"] == []
    assert student.put(path + "/preferences", headers=headers, json={"collect_memory": False}).status_code == 200
    assert record(attempt(5)) is None
    with Session(engine) as db:
        assert analytics_snapshot(db, lecturer_id, course["id"]) == []
        assert lecturer_insights(db, lecturer_id, course["id"]) == []


def test_demo_mode_is_opt_in(store):
    settings, _ = store
    with TestClient(create_app(settings.model_copy(update={"student_agent_demo": False}))) as owner, TestClient(
        create_app(settings.model_copy(update={"student_agent_demo": False}))
    ) as student:
        headers = login(owner)
        course = create_course(owner, headers)
        student_headers = login(student, "student@example.test")
        student_id = student.get("/api/v1/auth/session").json()["user"]["id"]
        assert owner.post("/api/v1/enrollments", headers=headers, json={
            "course_id": course["id"], "student_id": student_id,
        }).status_code == 201
        path = course_agent_path(course["id"])
        assert student.put(path, headers=student_headers).status_code == 200
        assert student.post(path + "/conversations", headers=student_headers, json={}).status_code == 403


def test_conversation_and_observation_ids_are_scoped_to_student_and_course(workspace, test_hash):
    owner, lecturer, student, headers, course, path, contexts, _, _, engine, _, student_id = workspace
    item = student.post(path + "/conversations", headers=headers,
                        json={"context_id": contexts[Activity.LECTURE_REVISION]}).json()
    thread = path + "/conversations/" + item["id"]
    with Session(engine) as db:
        peer = User(email="peer-agent@example.test", display_name="Fictional Peer", role="student",
                    password_hash=test_hash)
        objective = LearningObjective(course_id=course["id"], text="Identify a routing prefix.")
        db.add_all([peer, objective])
        db.flush()
        peer_id = peer.id
        observation = record_verified_attempt(db, student_id, course["id"], "student_learning", VerifiedAttempt(
            attempt_id=uuid4(), objective_id=objective.id, outcome="correct",
            observed_at=datetime.now(UTC) - timedelta(minutes=1), provenance="demo",
        ))
        db.commit()
    assert owner.post("/api/v1/enrollments", headers=lecturer, json={
        "course_id": course["id"], "student_id": peer_id,
    }).status_code == 201
    with TestClient(student.app) as peer:
        peer_headers = login(peer, "peer-agent@example.test")
        assert peer.put(path, headers=peer_headers).status_code == 200
        assert peer.get(path + "/conversations").json()["items"] == []
        assert peer.get(thread).status_code == 404
        assert peer.delete(thread, headers=peer_headers).status_code == 404
        assert peer.delete(f"{path}/memory/{observation}", headers=peer_headers).status_code == 404

    other = create_course(owner, lecturer, code="NET311")
    assert owner.post("/api/v1/enrollments", headers=lecturer, json={
        "course_id": other["id"], "student_id": student_id,
    }).status_code == 201
    other_path = course_agent_path(other["id"])
    assert student.put(other_path, headers=headers).status_code == 200
    assert student.get(other_path + "/conversations/" + item["id"]).status_code == 404
    assert student.get(thread).status_code == 200


def test_natural_tutoring_retains_answers_and_uses_general_knowledge(workspace):
    _, _, student, headers, _, path, contexts, provider, *_ = workspace
    created = student.post(path + "/conversations", headers=headers,
                           json={"context_id": contexts[Activity.LECTURE_REVISION]})
    assert created.status_code == 201
    thread = path + "/conversations/" + created.json()["id"]

    def send(question, answer):
        provider.result = StudentReply(answer=answer, insufficient_evidence=True, provenance="provider_output")
        response = student.post(thread + "/messages", headers=headers,
                                json={"request_id": str(uuid4()), "message": question})
        assert response.status_code == 200, response.text
        turn = response.json()
        assert turn["knowledge_basis"] == "general_knowledge"
        assert turn["citations"] == []
        return turn

    greeting = send("Hello!", "Hello! What would you like to study?")
    assert greeting["reply"]["answer"].startswith("Hello!")
    assert not provider.prompts[-1].sources
    first = send("Explain photosynthesis.", "Plants convert light into chemical energy.")
    assert not provider.prompts[-1].sources
    followup = send("Can you give me a practice question about that?",
                    "What happens to photosynthesis if a plant receives less light?")
    assert "less light" in followup["reply"]["answer"]
    history = provider.prompts[-1].history
    assert [(item.question, item.answer) for item in history] == [
        ("Hello!", greeting["reply"]["answer"]), ("Explain photosynthesis.", first["reply"]["answer"]),
    ]


def test_tutor_does_not_publish_unverified_official_details(workspace):
    _, _, student, headers, _, path, contexts, provider, *_ = workspace
    created = student.post(path + "/conversations", headers=headers,
                           json={"context_id": contexts[Activity.LECTURE_REVISION]})
    url = path + "/conversations/" + created.json()["id"] + "/messages"
    for question in ("When is the midterm?", "Any lecturer announcements?", "What is the exam date?"):
        response = student.post(url, headers=headers, json={"request_id": str(uuid4()), "message": question})
        assert response.status_code == 200
        assert response.json()["reply"]["provenance"] == "deterministic"
        assert "official course channel" in response.json()["reply"]["answer"]
    assert not provider.prompts
    provider.result = StudentReply(answer="The exam is on 12 December.", insufficient_evidence=True,
                                   provenance="provider_output")
    response = student.post(url, headers=headers, json={"request_id": str(uuid4()), "message": "Help me study."})
    assert response.status_code == 200
    assert "12 December" not in response.text
    assert response.json()["reply"]["provenance"] == "deterministic"


def test_verified_memory_and_preference_personalize_chat_and_plans(workspace):
    _, _, student, headers, course, path, contexts, provider, _, engine, _, student_id = workspace
    with Session(engine) as db:
        objective = LearningObjective(course_id=course["id"], text="Apply longest-prefix routing.")
        db.add(objective)
        db.flush()
        for offset in (2, 1):
            record_verified_attempt(db, student_id, course["id"], "student_learning", VerifiedAttempt(
                attempt_id=uuid4(), objective_id=objective.id, outcome="incorrect",
                misconception_code="prefix_confusion", observed_at=datetime.now(UTC) - timedelta(minutes=offset),
                provenance="live",
            ))
        db.commit()
    assert student.put(path + "/preferences", headers=headers, json={"study_style": "examples"}).status_code == 200
    context = {"context_id": contexts[Activity.LECTURE_REVISION]}
    created = student.post(path + "/conversations", headers=headers, json=context)
    thread = path + "/conversations/" + created.json()["id"]
    response = student.post(thread + "/messages", headers=headers,
                            json={"request_id": str(uuid4()), "message": "Explain routing prefixes."})
    assert response.status_code == 200
    assert response.json()["knowledge_basis"] == "course_sources"
    prompt = provider.prompts[-1]
    assert prompt.preference == "examples"
    assert prompt.learning_signals[0].recent_outcomes == ("incorrect", "incorrect")
    assert prompt.learning_signals[0].recurring_misconceptions == ("prefix_confusion",)
    assert "attempt_id" not in prompt.model_dump_json()

    provider.result = StudentReply(answer="1. Compare a /16 route with a /24 route using a fictional packet.",
                                   insufficient_evidence=True, provenance="provider_output")
    result = student.post(path + "/plans", headers=headers, json=context)
    assert result.status_code == 201, result.text
    item = result.json()["items"][0]
    assert item["activity_basis"] == "ai_assisted"
    assert item["activity"] == "Compare a /16 route with a /24 route using a fictional packet."
    assert item["difficulty"] == "foundational" and len(item["evidence_ids"]) == 2
    assert provider.prompts[-1].practice_targets[0].recent_outcomes == ("incorrect", "incorrect")
    assert student.get(path + "/plans", params=context).json()[0] == result.json()

    assert student.put(path + "/preferences", headers=headers, json={"collect_memory": False}).status_code == 200
    provider.result = None
    assert student.post(thread + "/messages", headers=headers,
                        json={"request_id": str(uuid4()), "message": "Explain routing again."}).status_code == 200
    assert not provider.prompts[-1].learning_signals


def test_revoked_material_is_excluded_from_followup_history(workspace):
    owner, lecturer, student, headers, course, path, contexts, provider, grants, *_ = workspace
    material = upload(owner, lecturer, course, file=("kestrel.docx", docx("Kestrel routes use a private worksheet."),
                                                     MIME_TYPES["docx"])).json()
    grants.add(material["id"])
    created = student.post(path + "/conversations", headers=headers,
                           json={"context_id": contexts[Activity.LECTURE_REVISION]})
    url = path + "/conversations/" + created.json()["id"] + "/messages"
    first = student.post(url, headers=headers, json={"request_id": str(uuid4()), "message": "Explain kestrel routes."})
    assert first.status_code == 200 and first.json()["citations"]
    grants.clear()
    second = student.post(url, headers=headers, json={"request_id": str(uuid4()), "message": "Can you explain that?"})
    assert second.status_code == 200
    assert not provider.prompts[-1].history
    assert "private worksheet" not in provider.prompts[-1].model_dump_json()
