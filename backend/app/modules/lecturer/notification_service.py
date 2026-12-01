from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.lecturer.course_models import Course
from app.modules.lecturer.mission_models import LearningMission
from app.modules.lecturer.recommendation_service import inspect, reconcile
from app.modules.lecturer.workspace_models import LecturerNotification
from app.modules.lecturer.workspace_schemas import Category, Preferences


DEADLINE_WINDOW = timedelta(days=3)
ACTIVITY_WINDOW = timedelta(days=7)


@dataclass(frozen=True)
class Event:
    category: Category
    key: str
    title: str
    href: str


def course_events(db: Session, course: Course, preferences: Preferences, now: datetime):
    if preferences.recommendations:
        evaluation = inspect(db, course, now=now)
        reconcile(db, evaluation)
        for row in evaluation.rows.values():
            if row.status == "pending" and row.id in evaluation.candidates and evaluation.candidates[row.id].priority == "high":
                # Review actions do not create another alert for the same finding.
                yield Event("recommendations", f"high:{row.id}", "High-priority teaching recommendation",
                            f"/lecturer/recommendations?course_id={course.id}&recommendation={row.id}")
            for marker in row.history:
                if marker["status"] == "resolved" and datetime.fromisoformat(marker["at"]) >= now - ACTIVITY_WINDOW:
                    yield Event("recommendations", f"resolved:{row.id}:{marker['at']}", "Teaching recommendation resolved",
                                f"/lecturer/recommendations?course_id={course.id}&recommendation={row.id}")

    if not (preferences.mission_deadlines or preferences.course_activity):
        return
    missions = db.scalars(select(LearningMission).where(
        LearningMission.course_id == course.id, LearningMission.status.in_(("published", "draft")),
    ))
    for mission in missions:
        href = f"/lecturer/missions/{mission.id}"
        due = mission.due_at
        if preferences.mission_deadlines and due is not None and now < due <= now + DEADLINE_WINDOW and mission.status == "published":
            yield Event("mission_deadlines", f"due:{mission.id}:{due.isoformat()}", "Learning mission deadline approaching", href)
        if preferences.mission_deadlines and due is not None and due <= now + DEADLINE_WINDOW and mission.status == "draft":
            yield Event("mission_deadlines", f"draft:{mission.id}:{due.isoformat()}", "Draft mission needs deadline review", href)
        if (preferences.course_activity and mission.status == "published" and mission.published_at
                and now - ACTIVITY_WINDOW <= mission.published_at <= now):
            yield Event("course_activity", f"published:{mission.id}:{mission.published_at.isoformat()}",
                        "Mission published. Review its course listing", href)


def refresh(db: Session, lecturer_id: str, preferences: Preferences, now: datetime) -> None:
    courses = db.scalars(select(Course).where(
        Course.lecturer_id == lecturer_id, Course.status == "active",
    ).order_by(Course.id).with_for_update()).all()
    for course in courses:
        events = {
            str(uuid5(NAMESPACE_URL, f"lecturer-agent:{lecturer_id}:{course.id}:{event.key}")): event
            for event in course_events(db, course, preferences, now)
        }
        keys = list(events)
        for start in range(0, len(keys), 250):
            identifiers = keys[start:start + 250]
            existing = set(db.scalars(select(LecturerNotification.id).where(LecturerNotification.id.in_(identifiers))))
            db.add_all([
                LecturerNotification(id=key, lecturer_id=lecturer_id, course_id=course.id, category=events[key].category,
                                     title=events[key].title, href=events[key].href, created_at=now)
                for key in identifiers if key not in existing
            ])
