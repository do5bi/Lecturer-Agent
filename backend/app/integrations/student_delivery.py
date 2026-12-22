"""Transactional delivery from lecturer-owned publication and enrollment workflows."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.modules.lecturer.course_models import LearningObjective
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.mission_models import LearningMission, MissionObjective
from app.modules.student.models import Assignment


def deliver_mission(db: Session, mission: LearningMission, *, enrollment_id: str | None = None) -> None:
    if mission.status != "published" or mission.published_at is None or mission.due_at is None:
        return
    assigned = select(Assignment.enrollment_id).where(
        Assignment.mission_id == mission.id, Assignment.published_at == mission.published_at,
    )
    recipients = select(CourseEnrollment.id).join(User, CourseEnrollment.student_id == User.id).where(
        CourseEnrollment.course_id == mission.course_id, CourseEnrollment.status == "active",
        User.is_active, User.role == "student", ~CourseEnrollment.id.in_(assigned),
    )
    if enrollment_id:
        recipients = recipients.where(CourseEnrollment.id == enrollment_id)
    ids = db.scalars(recipients).all()
    if not ids:
        return
    objectives = db.scalars(
        select(LearningObjective.text).join(MissionObjective, MissionObjective.objective_id == LearningObjective.id)
        .where(MissionObjective.mission_id == mission.id, LearningObjective.archived_at.is_(None))
        .order_by(LearningObjective.created_at, LearningObjective.id)
    ).all()
    snapshot = {
        "title": mission.title, "description": mission.description, "instructions": mission.instructions,
        "topic_id": mission.topic_id, "objectives": list(objectives),
    }
    db.add_all(Assignment(enrollment_id=key, mission_id=mission.id, published_at=mission.published_at,
                          due_at=mission.due_at, snapshot=snapshot) for key in ids)


def deliver_enrollment(db: Session, enrollment: CourseEnrollment) -> None:
    for mission in db.scalars(select(LearningMission).where(
        LearningMission.course_id == enrollment.course_id, LearningMission.status == "published",
    )):
        deliver_mission(db, mission, enrollment_id=enrollment.id)


def cancel_delivery(db: Session, mission: LearningMission) -> None:
    db.execute(update(Assignment).where(
        Assignment.mission_id == mission.id, Assignment.published_at == mission.published_at,
        Assignment.state.in_(("assigned", "in_progress")),
    ).values(state="cancelled", cancelled_at=mission.archived_at))


def mission_progress(db: Session, mission: LearningMission) -> list[tuple[str, str, object]]:
    """Each actively enrolled student's state for the current publication, by name.

    Returns (display name, state, time of the latest change). Submission text is never read here.
    """
    if mission.published_at is None:
        return []
    rows = db.execute(
        select(User.display_name, Assignment.state, Assignment.published_at, Assignment.started_at,
               Assignment.completed_at, Assignment.cancelled_at)
        .join(CourseEnrollment, CourseEnrollment.id == Assignment.enrollment_id)
        .join(User, User.id == CourseEnrollment.student_id)
        .where(Assignment.mission_id == mission.id, Assignment.published_at == mission.published_at,
               CourseEnrollment.status == "active")
        .order_by(User.display_name, Assignment.id)
    ).all()
    return [(name, state, cancelled or completed or started or published)
            for name, state, published, started, completed, cancelled in rows]
