from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.identity import User
from app.modules.ai_agent.contracts import (
    ActivityContext, DEMO_COURSE_ID, DEMO_STUDENT_EMAIL, StudentAgentContracts,
)
from app.modules.lecturer.course_models import Course
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.policy_schemas import Activity, Assistance
from app.modules.lecturer.policy_service import get_effective_policy


def resolve_policy(db: Session, enrollment: CourseEnrollment, course: Course,
                   contracts: StudentAgentContracts, context_id: str | None):
    if contracts.resolve_activity:
        context = contracts.resolve_activity(db, enrollment, context_id)
    elif (contracts.demo and context_id is None and enrollment.course_id == DEMO_COURSE_ID
          and db.get(User, enrollment.student_id).email == DEMO_STUDENT_EMAIL):
        context = ActivityContext(Activity.LECTURE_REVISION, "demo")
    else:
        context = None
    if context is None:
        raise HTTPException(403, "This activity could not be verified for assistance.")
    policy = get_effective_policy(db, course, context.activity)
    if policy.effective.level == Assistance.DISABLED:
        raise HTTPException(403, "AI assistance is disabled for this activity.")
    return context, policy
