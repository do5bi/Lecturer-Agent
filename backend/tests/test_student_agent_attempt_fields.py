"""Module 3: optional question_id and source, and the controlled misconception vocabulary. Fictional data only."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.ai_agent.insights import analytics_snapshot
from app.modules.ai_agent.learning import MISCONCEPTION_CODES, VerifiedAttempt, record_verified_attempt
from app.modules.ai_agent.models import Observation
from app.modules.lecturer.course_models import LearningObjective
from app.seed_development import DEMO_COURSE_ID, DEV_EMAIL, seed
from test_courses import PASSWORD, login, store, test_hash  # noqa: F401  (pytest fixtures)

STUDENT = "maya.chen@example.test"


def attempt(objective_id, **fields):
    return VerifiedAttempt(attempt_id=uuid4(), objective_id=objective_id, outcome="incorrect",
                           misconception_code="wrong_block_size", observed_at=datetime.now(UTC) - timedelta(minutes=5),
                           provenance="demo", **fields)


def test_vocabulary_and_optional_fields_are_validated():
    objective = uuid4()
    assert {"prefix_confusion", "prefix_to_mask_conversion", "wrong_block_size"} <= MISCONCEPTION_CODES
    legacy = attempt(objective)
    assert legacy.question_id is None and legacy.source is None
    full = attempt(objective, question_id="quiz-1:network", source="practice")
    assert full.question_id == "quiz-1:network" and full.source == "practice"
    with pytest.raises(ValidationError):
        VerifiedAttempt.model_validate({**legacy.model_dump(), "misconception_code": "made_up_code"})
    with pytest.raises(ValidationError):
        attempt(objective, source="chat")
    with pytest.raises(ValidationError):
        attempt(objective, question_id="has spaces")


def test_question_id_and_source_reach_the_analytics_snapshot(store, monkeypatch, test_hash):
    settings, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        db.execute(update(User).where(User.email == STUDENT).values(password_hash=test_hash))
        db.commit()
        objective = db.scalar(select(LearningObjective.id).where(LearningObjective.course_id == DEMO_COURSE_ID))
        student_id = db.scalar(select(User.id).where(User.email == STUDENT))
        lecturer_id = db.scalar(select(User.id).where(User.email == DEV_EMAIL))
    with TestClient(create_app(settings)) as client:
        headers = login(client, STUDENT)
        agent = f"/api/v1/student/courses/{DEMO_COURSE_ID}/agent"
        assert client.put(agent, headers=headers).status_code == 200
        assert client.put(agent + "/preferences", headers=headers, json={
            "study_style": None, "collect_memory": True, "share_lecturer": False, "share_analytics": True,
        }).status_code == 200
    with Session(engine) as db:
        new = attempt(objective, question_id="quiz-1:network", source="practice")
        old = attempt(objective)
        assert record_verified_attempt(db, student_id, DEMO_COURSE_ID, "student_learning", new)
        assert record_verified_attempt(db, student_id, DEMO_COURSE_ID, "student_learning", old)
        db.commit()
        # An identical retry stays idempotent; changing the new fields is a conflicting payload.
        assert record_verified_attempt(db, student_id, DEMO_COURSE_ID, "student_learning", new)
        with pytest.raises(Exception) as conflict:
            record_verified_attempt(db, student_id, DEMO_COURSE_ID, "student_learning",
                                    new.model_copy(update={"question_id": "quiz-1:other"}))
        assert getattr(conflict.value, "status_code", None) == 409
        db.rollback()
        stored = {row.attempt_id: row for row in db.scalars(select(Observation))}
        assert stored[str(new.attempt_id)].question_id == "quiz-1:network"
        assert stored[str(new.attempt_id)].activity_source == "practice"
        events = {event.question_id: event for event in analytics_snapshot(db, lecturer_id, DEMO_COURSE_ID)}
        assert events["quiz-1:network"].source == "practice"
        assert events[None].source is None  # Old producers keep working.
        assert events["quiz-1:network"].misconception_code == "wrong_block_size"
