"""Server-owned activity keys for the Module 3 integration."""

from sqlalchemy.orm import Session

from app.modules.ai_agent.contracts import ActivityContext
from app.modules.lecturer.course_models import Course, CourseTopic
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.material_models import LearningMaterial
from app.modules.lecturer.policy_schemas import Activity
from app.modules.student.access import visible_materials


def resolve_activity(db: Session, enrollment: CourseEnrollment, context_id: str | None) -> ActivityContext | None:
    if not context_id or enrollment.status != "active":
        return None
    course = db.get(Course, enrollment.course_id)
    topic = db.get(CourseTopic, context_id)
    if (course is None or course.status != "active" or topic is None or topic.course_id != course.id
            or topic.archived_at is not None):
        return None
    return ActivityContext(Activity.LECTURE_REVISION, f"{enrollment.updated_at.isoformat()}/{topic.updated_at.isoformat()}")


def material_grants(db: Session, enrollment: CourseEnrollment) -> list[str]:
    """Materials the Personal Agent may read and cite for this enrollment.

    A material qualifies only when the student can already open it (shared, on an active topic) and the
    lecturer separately approved it for the agent. Checked again on every call, so a revoked approval
    disappears from the next result.
    """
    if enrollment.status != "active":
        return []
    course = db.get(Course, enrollment.course_id)
    if course is None or course.status != "active":
        return []
    return [material.id for material in db.scalars(visible_materials().where(
        LearningMaterial.course_id == course.id, LearningMaterial.agent_use.is_(True)))]
