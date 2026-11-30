from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.identity import utc_now
from app.modules.lecturer.course_models import Course
from app.modules.lecturer.policy_models import AcademicPolicy
from app.modules.lecturer.policy_schemas import Activity, Assistance, CoursePolicies, EffectivePolicy, PolicyInput, PolicyView


PROTECTED = frozenset({Activity.OFFICIAL_QUIZZES, Activity.MIDTERM_EXAMINATIONS, Activity.FINAL_EXAMINATIONS})
RECOMMENDED = {
    Activity.LECTURE_REVISION: Assistance.FULL,
    Activity.INDIVIDUAL_ASSIGNMENTS: Assistance.HINTS,
    **dict.fromkeys(PROTECTED, Assistance.DISABLED),
}


def policy_view(course: Course, activity: Activity, row: AcademicPolicy | None) -> PolicyView:
    recommended = RECOMMENDED.get(activity)
    configured = Assistance(row.level) if row is not None and row.level is not None else None
    if course.status == "archived":
        effective = EffectivePolicy(level=Assistance.DISABLED, reason="archived_course")
    elif activity in PROTECTED:
        effective = EffectivePolicy(level=Assistance.DISABLED, reason="protected_assessment")
    elif configured is not None:
        effective = EffectivePolicy(level=configured, reason="configured")
    elif recommended is not None:
        effective = EffectivePolicy(level=recommended, reason="recommended")
    else:
        effective = EffectivePolicy(level=Assistance.DISABLED, reason="unconfigured")
    return PolicyView(
        course_id=course.id, activity=activity, protected_assessment=activity in PROTECTED,
        recommended_level=recommended, configured_level=configured,
        explanation=row.explanation if row else "", instructions=row.instructions if row else "",
        updated_at=row.updated_at if row else None, revision=row.revision if row else 0, effective=effective,
    )


def get_effective_policy(db: Session, course: Course, activity: Activity) -> PolicyView:
    """Resolve policy for a course the caller has already authorized.

    Consumers must use effective.level to gate AI and must never let mission or user
    instructions grant additional permissions. This service does not invoke an AI runtime.
    """
    return policy_view(course, activity, db.get(AcademicPolicy, (course.id, activity)))


def list_policies(db: Session, course: Course) -> CoursePolicies:
    rows = {row.activity: row for row in db.scalars(
        select(AcademicPolicy).where(AcademicPolicy.course_id == course.id)
    )}
    return CoursePolicies(course_id=course.id, course_status=course.status,
                          policies=[policy_view(course, activity, rows.get(activity)) for activity in Activity])


def save_policy(db: Session, course: Course, activity: Activity, body: PolicyInput, revision: int) -> PolicyView:
    row = db.get(AcademicPolicy, (course.id, activity))
    if revision != (row.revision if row else 0):
        raise HTTPException(409, "This policy changed. Reload policies before saving.")
    if row is None:
        row = AcademicPolicy(course_id=course.id, activity=activity, revision=0)
        db.add(row)
    row.level, row.explanation, row.instructions = body.level, body.explanation, body.instructions
    row.revision += 1
    row.updated_at = utc_now()
    result = policy_view(course, activity, row)
    db.commit()
    return result


def restore_policies(db: Session, course: Course) -> CoursePolicies:
    rows = db.scalars(select(AcademicPolicy).where(
        AcademicPolicy.course_id == course.id, AcademicPolicy.level.is_not(None),
    ))
    now = utc_now()
    for row in rows:
        row.level, row.explanation, row.instructions = None, "", ""
        row.revision += 1
        row.updated_at = now
    result = list_policies(db, course)
    db.commit()
    return result
