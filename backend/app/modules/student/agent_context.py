"""Server-owned activity keys for the Module 3 integration."""

from sqlalchemy.orm import Session

from app.modules.ai_agent.contracts import ActivityContext
from app.modules.lecturer.course_models import Course, CourseTopic
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.policy_schemas import Activity


def resolve_activity(db: Session, enrollment: CourseEnrollment, context_id: str | None) -> ActivityContext | None:
    if not context_id or enrollment.status != "active":
        return None
    course = db.get(Course, enrollment.course_id)
    topic = db.get(CourseTopic, context_id)
    if (course is None or course.status != "active" or topic is None or topic.course_id != course.id
            or topic.archived_at is not None):
        return None
    return ActivityContext(Activity.LECTURE_REVISION, f"{enrollment.updated_at.isoformat()}/{topic.updated_at.isoformat()}")
