from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.identity import User
from app.modules.ai_agent.models import StudentAgent
from app.modules.ai_agent.schemas import StudentAgentStatus
from app.modules.lecturer.course_models import Course
from app.modules.lecturer.enrollment_models import CourseEnrollment


def agent_scope(db: Session, student_id: str, course_id: str) -> tuple[CourseEnrollment, Course]:
    row = db.execute(
        select(CourseEnrollment, Course)
        .join(Course, Course.id == CourseEnrollment.course_id)
        .join(User, User.id == CourseEnrollment.student_id)
        .where(Course.id == course_id, User.id == student_id, User.role == "student", User.is_active)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Course enrollment not found.")
    return row[0], row[1]


def require_active_scope(enrollment: CourseEnrollment, course: Course) -> None:
    if enrollment.status != "active" or course.status != "active":
        raise HTTPException(404, "Active course enrollment not found.")


def find_agent(db: Session, enrollment_id: str) -> StudentAgent | None:
    return db.scalar(select(StudentAgent).where(StudentAgent.enrollment_id == enrollment_id))


def agent_status(db: Session, student_id: str, course_id: str) -> StudentAgentStatus:
    enrollment, course = agent_scope(db, student_id, course_id)
    if enrollment.status != "active" or course.status != "active":
        return StudentAgentStatus(course_id=course.id, state="inactive")
    return status_view(course.id, find_agent(db, enrollment.id))


def status_view(course_id: str, agent: StudentAgent | None) -> StudentAgentStatus:
    if agent is None:
        return StudentAgentStatus(course_id=course_id, state="unprovisioned")
    return StudentAgentStatus(course_id=course_id, state="active", agent_id=agent.id, created_at=agent.created_at)


def provision_agent(db: Session, student_id: str, course_id: str) -> StudentAgentStatus:
    enrollment, course = agent_scope(db, student_id, course_id)
    require_active_scope(enrollment, course)
    existing = find_agent(db, enrollment.id)
    if existing is not None:
        return status_view(course_id, existing)

    agent = StudentAgent(enrollment_id=enrollment.id)
    db.add(agent)
    try:
        db.flush()
        enrollment, course = agent_scope(db, student_id, course_id)
        require_active_scope(enrollment, course)
        result = status_view(course_id, agent)
        db.commit()
    except IntegrityError:
        db.rollback()
        enrollment, course = agent_scope(db, student_id, course_id)
        require_active_scope(enrollment, course)
        existing = find_agent(db, enrollment.id)
        if existing is None:
            raise
        return status_view(course_id, existing)
    return result


def active_agent(db: Session, student_id: str, course_id: str) -> tuple[StudentAgent, CourseEnrollment, Course]:
    enrollment, course = agent_scope(db, student_id, course_id)
    require_active_scope(enrollment, course)
    agent = find_agent(db, enrollment.id)
    if agent is None:
        raise HTTPException(404, "Provision the student agent first.")
    return agent, enrollment, course
