"""Privacy-filtered read contracts for application-level consumers."""

from collections import defaultdict
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.identity import User
from app.modules.ai_agent.learning import detected_misconceptions
from app.modules.ai_agent.models import Observation, Preferences, StudentAgent
from app.modules.ai_agent.schemas import MisconceptionView
from app.modules.lecturer.course_models import Course, LearningObjective
from app.modules.lecturer.course_schemas import UtcDateTime
from app.modules.lecturer.enrollment_models import CourseEnrollment


class LearningEvent(BaseModel):
    event_id: str
    schema_version: Literal[1] = 1
    type: Literal["objective.practice_observed"] = "objective.practice_observed"
    course_id: UUID
    objective_id: UUID
    subject: UUID
    outcome: Literal["correct", "incorrect"]
    misconception_code: str | None
    practice_plan_id: int | None
    occurred_at: UtcDateTime
    provenance: Literal["demo", "live"]
    question_id: str | None = None
    source: Literal["quiz", "assignment", "lab", "practice"] | None = None


class LecturerInsight(BaseModel):
    subject: UUID
    misconceptions: list[MisconceptionView]
    provenance: Literal["live", "demo"]


def owned_course_scope(db: Session, lecturer_id: str, course_id: str) -> None:
    authorized = db.scalar(select(Course.id).join(User, User.id == Course.lecturer_id).where(
        Course.id == course_id, Course.status == "active", User.id == lecturer_id,
        User.is_active, User.role == "lecturer",
    ))
    if authorized is None:
        raise HTTPException(404, "Active course not found.")


def shared_rows(course_id: str, lecturer_id: str, audience: Literal["lecturer", "analytics"]):
    consent = Preferences.share_lecturer if audience == "lecturer" else Preferences.share_analytics
    return (select(StudentAgent.id, Observation)
            .join(Observation, Observation.agent_id == StudentAgent.id)
            .join(Preferences, Preferences.agent_id == StudentAgent.id)
            .join(CourseEnrollment, CourseEnrollment.id == StudentAgent.enrollment_id)
            .join(Course, Course.id == CourseEnrollment.course_id)
            .join(User, User.id == CourseEnrollment.student_id)
            .join(LearningObjective, LearningObjective.id == Observation.objective_id)
            .where(Course.id == course_id, Course.lecturer_id == lecturer_id, Course.status == "active",
                   CourseEnrollment.status == "active",
                   User.is_active, User.role == "student", consent.is_(True),
                   LearningObjective.course_id == course_id, LearningObjective.archived_at.is_(None),
                   Observation.outcome != "erased").order_by(Observation.id))


def lecturer_insights(db: Session, lecturer_id: str, course_id: str) -> list[LecturerInsight]:
    """Only call with the authenticated lecturer identity."""
    owned_course_scope(db, lecturer_id, course_id)
    groups = defaultdict(list)
    for subject, observation in db.execute(shared_rows(course_id, lecturer_id, "lecturer")):
        groups[subject, observation.provenance].append(observation)
    summaries = []
    for (subject, provenance), rows in groups.items():
        misconceptions = detected_misconceptions(rows)
        if misconceptions:
            summaries.append(LecturerInsight(subject=subject, misconceptions=misconceptions, provenance=provenance))
    return summaries


def analytics_snapshot(db: Session, lecturer_id: str, course_id: str) -> list[LearningEvent]:
    """Course-owner-scoped read for Module 4 after it authorizes the current viewer.

    A fresh snapshot replaces the prior course snapshot. Missing event IDs
    are revocations, including when an enrollment or consent is withdrawn.
    """
    owned_course_scope(db, lecturer_id, course_id)
    return [
        LearningEvent(event_id=str(uuid5(NAMESPACE_URL, f"lecturer-agent:{subject}:{row.source}:{row.attempt_id}:{row.objective_id}")), course_id=course_id,
                      objective_id=row.objective_id, subject=subject, outcome=row.outcome,
                      misconception_code=row.misconception_code, practice_plan_id=row.practice_plan_id,
                      occurred_at=row.observed_at,
                      provenance=row.provenance, question_id=row.question_id, source=row.activity_source)
        for subject, row in db.execute(shared_rows(course_id, lecturer_id, "analytics"))
    ]
