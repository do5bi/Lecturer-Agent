"""Thin adapters between Module 4 and the rest of the application.

Module 4 only reads other modules. It maps their records into `engine.Evidence`
and keeps a replaceable cache in its own `analytics_evidence` table.
"""

import logging
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.modules.analytics.engine import Concept, Consent, Evidence, Graph
from app.modules.analytics.models import AnalyticsConcept, AnalyticsConsent, AnalyticsEvidence, AnalyticsPrerequisite
from app.modules.lecturer.enrollment_models import CourseEnrollment


log = logging.getLogger(__name__)


def load_graph(db: Session, course_id: str) -> Graph:
    concepts = db.scalars(select(AnalyticsConcept).where(AnalyticsConcept.course_id == course_id)
                          .order_by(AnalyticsConcept.position, AnalyticsConcept.name)).all()
    ids = {item.id for item in concepts}
    edges = db.execute(select(AnalyticsPrerequisite.prerequisite_id, AnalyticsPrerequisite.concept_id)
                       .where(AnalyticsPrerequisite.concept_id.in_(ids))).all()
    return Graph([Concept(item.id, item.name) for item in concepts], [(before, after) for before, after in edges])


def load_evidence(db: Session, course_id: str, student_ids: Iterable[str] | None = None) -> list[Evidence]:
    query = select(AnalyticsEvidence).where(AnalyticsEvidence.course_id == course_id)
    if student_ids is not None:
        query = query.where(AnalyticsEvidence.student_id.in_(list(student_ids)))
    return [Evidence(row.student_id, row.concept_id, row.source, row.question_id, row.correct, row.misconception, row.ts)
            for row in db.scalars(query)]


def active_students(db: Session, course_id: str) -> list[str]:
    return list(db.scalars(select(CourseEnrollment.student_id).where(
        CourseEnrollment.course_id == course_id, CourseEnrollment.status == "active")))


def load_consent(db: Session, student_ids: Iterable[str]) -> dict[str, Consent]:
    rows = db.scalars(select(AnalyticsConsent).where(AnalyticsConsent.student_id.in_(list(student_ids))))
    return {row.student_id: Consent(row.share_progress, row.share_misconceptions) for row in rows}


# ---------------------------------------------------------------- Module 3 ---

def naive_utc(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


MODULE3_SOURCES = frozenset({"quiz", "assignment", "lab", "practice"})


def map_module3_event(event: Mapping, student_id: str, concept_id: str) -> dict:
    """Map one Module 3 `objective.practice_observed` v1 event to an evidence row.

    `question_id` and `source` are optional in v1 events. Without a question ID, every
    attempt counts as its own question, so the impact view may treat repeats as fresh.
    A missing or unknown source maps to `practice`.
    """
    occurred = event["occurred_at"]
    if isinstance(occurred, str):
        occurred = datetime.fromisoformat(occurred.replace("Z", "+00:00"))
    event_id = str(event["event_id"])
    return {
        "student_id": student_id, "concept_id": concept_id,
        "source": event.get("source") if event.get("source") in MODULE3_SOURCES else "practice",
        "question_id": str(event.get("question_id") or f"m3:{event_id}")[:64],
        "correct": event["outcome"] == "correct", "misconception": event.get("misconception_code"),
        "ts": naive_utc(occurred), "provenance": "module3", "external_id": event_id,
    }


def module3_subject_students(db: Session, subjects: Iterable[str]) -> dict[str, str]:
    """Resolve Module 3 agent IDs to student IDs through a read-only join."""
    from app.modules.ai_agent.models import StudentAgent  # Present only once Module 3 is merged.

    rows = db.execute(select(StudentAgent.id, CourseEnrollment.student_id)
                      .join(CourseEnrollment, CourseEnrollment.id == StudentAgent.enrollment_id)
                      .where(StudentAgent.id.in_([str(item) for item in subjects])))
    return {agent: student for agent, student in rows}


def replace_module3_snapshot(db: Session, course_id: str, events: Iterable[Mapping],
                             resolve_subjects: Callable[[Session, Iterable[str]], Mapping[str, str]]) -> int:
    """Replace this course's Module 3 evidence with the current snapshot.

    Absent events are revocations (withdrawn consent, enrollment, or erased memory).
    Module 3 owns the sharing choice per course; `course_consent` reads it from this cache.
    """
    events = [dict(item) for item in events]
    objectives = dict(db.execute(select(AnalyticsConcept.objective_id, AnalyticsConcept.id).where(
        AnalyticsConcept.course_id == course_id, AnalyticsConcept.objective_id.is_not(None))).all())
    students = resolve_subjects(db, {str(item["subject"]) for item in events})
    db.execute(delete(AnalyticsEvidence).where(AnalyticsEvidence.course_id == course_id,
                                               AnalyticsEvidence.provenance == "module3"))
    stored = 0
    for event in events:
        student_id, concept_id = students.get(str(event["subject"])), objectives.get(str(event["objective_id"]))
        if student_id is None or concept_id is None:
            continue
        db.add(AnalyticsEvidence(course_id=course_id, **map_module3_event(event, student_id, concept_id)))
        stored += 1
    db.commit()
    return stored


def module3_course_students(db: Session, course_id: str) -> set[str]:
    """Students with a Module 3 agent in this course. Module 3 owns their sharing choice here."""
    try:
        from app.modules.ai_agent.models import StudentAgent
    except ImportError:
        return set()
    return set(db.scalars(select(CourseEnrollment.student_id)
                          .join(StudentAgent, StudentAgent.enrollment_id == CourseEnrollment.id)
                          .where(CourseEnrollment.course_id == course_id)))


def course_consent(db: Session, course_id: str, student_ids: Iterable[str]) -> dict[str, Consent]:
    """Consent within one course.

    A student with a Module 3 agent here shares only while Module 3's latest snapshot
    released evidence for them in this course. Turning sharing off removes them at the next sync.
    """
    ids = list(student_ids)
    consent = load_consent(db, ids)
    managed = module3_course_students(db, course_id) & set(ids)
    if managed:
        released = set(db.scalars(select(AnalyticsEvidence.student_id).where(
            AnalyticsEvidence.course_id == course_id, AnalyticsEvidence.provenance == "module3",
            AnalyticsEvidence.student_id.in_(managed))))
        consent.update({sid: Consent(sid in released, sid in released) for sid in managed})
    return consent


def sync_from_module3(db: Session, lecturer_id: str, course_id: str) -> int | None:
    """Pull the current Module 3 snapshot when Module 3 is installed. Returns None otherwise."""
    try:
        from app.modules.ai_agent.insights import analytics_snapshot
    except ImportError:
        return None
    try:
        events = [event.model_dump() for event in analytics_snapshot(db, lecturer_id, course_id)]
        return replace_module3_snapshot(db, course_id, events, module3_subject_students)
    except Exception:  # Analytics must stay readable if the producer fails.
        db.rollback()
        log.warning("Module 3 analytics snapshot unavailable for a course.", exc_info=False)
        return None
