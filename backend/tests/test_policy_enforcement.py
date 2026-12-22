"""What the Academic Policies page claims about the student Personal Agent, checked with the real app wiring.

The agent runs under Module 2's resolve_activity, which verifies lecture topics only, so it applies the
Lecture Revision level. Fictional NET302 accounts only.
"""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.ai_agent.provider import MockStudentProvider
from app.modules.lecturer.course_models import CourseTopic
from app.seed_development import DEMO_COURSE_ID, DEV_EMAIL, seed
from test_courses import PASSWORD, login, store, test_hash  # noqa: F401  (pytest fixtures)

MAYA = "maya.chen@example.test"
AGENT = f"/api/v1/student/courses/{DEMO_COURSE_ID}/agent"


class Recording(MockStudentProvider):
    def __init__(self):
        self.calls = 0

    async def respond(self, prompt):
        self.calls += 1
        return await super().respond(prompt)


@pytest.fixture
def net302(store, monkeypatch, test_hash):
    settings, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        db.execute(update(User).where(User.email == MAYA).values(password_hash=test_hash))
        db.commit()
        topic = db.scalar(select(CourseTopic.id).where(CourseTopic.course_id == DEMO_COURSE_ID))
    provider = Recording()
    app = create_app(settings.model_copy(update={"ai_provider": "mock"}), student_provider=provider)
    with TestClient(app) as lecturer, TestClient(app) as student:
        lecturer_headers = login(lecturer, DEV_EMAIL)
        student_headers = login(student, MAYA)
        assert student.put(AGENT, headers=student_headers).status_code == 200

        def set_level(activity, level):
            path = f"/api/v1/academic-policies/{DEMO_COURSE_ID}/{activity}"
            revision = lecturer.get(f"/api/v1/academic-policies/{DEMO_COURSE_ID}").json()
            revision = next(item["revision"] for item in revision["policies"] if item["activity"] == activity)
            response = lecturer.put(path, headers=lecturer_headers,
                                    json={"level": level, "revision": revision, "confirmed": True})
            assert response.status_code == 200, response.text

        def ask():
            conversation = student.post(AGENT + "/conversations", headers=student_headers, json={"context_id": topic})
            if conversation.status_code != 201:
                return conversation
            return student.post(f"{AGENT}/conversations/{conversation.json()['id']}/messages", headers=student_headers,
                                json={"request_id": str(uuid4()), "message": "How does routing use prefixes?"})
        yield set_level, ask, provider


def test_full_assistance_on_lecture_revision_uses_the_model(net302):
    _, ask, provider = net302
    assert ask().status_code == 200 and provider.calls == 1


@pytest.mark.parametrize("level", ["guided_hints", "conceptual_guidance"])
def test_limited_lecture_revision_levels_give_a_fixed_prompt_without_the_model(net302, level):
    set_level, ask, provider = net302
    set_level("lecture_revision", level)
    reply = ask()
    assert reply.status_code == 200 and reply.json()["reply"]["provenance"] == "deterministic"
    assert provider.calls == 0


def test_disabled_lecture_revision_turns_the_agent_off(net302):
    set_level, ask, provider = net302
    set_level("lecture_revision", "disabled")
    assert ask().status_code == 403 and provider.calls == 0


def test_other_activity_levels_are_saved_but_not_applied_by_the_agent(net302):
    set_level, ask, provider = net302
    for activity in ("individual_assignments", "group_projects", "practice_quizzes", "post_assessment_review"):
        set_level(activity, "disabled")
    assert ask().status_code == 200 and provider.calls == 1
