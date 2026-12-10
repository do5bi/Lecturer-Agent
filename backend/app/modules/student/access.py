from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.auth import CsrfHeader, CurrentIdentity, Identity, verify_csrf
from app.modules.lecturer.course_models import Course, CourseTopic
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.material_models import LearningMaterial


def require_student(identity: CurrentIdentity) -> Identity:
    if identity.user.role != "student":
        raise HTTPException(403, "A student account is required.")
    return identity


Student = Annotated[Identity, Depends(require_student)]


def require_student_write(student: Student, csrf: CsrfHeader = None) -> Identity:
    verify_csrf(student, csrf)
    return student


StudentWrite = Annotated[Identity, Depends(require_student_write)]


def enrollments(student_id: str):
    return select(Course, CourseEnrollment).join(CourseEnrollment, CourseEnrollment.course_id == Course.id).where(
        CourseEnrollment.student_id == student_id, CourseEnrollment.status == "active", Course.status == "active",
    )


def course_access(db: Session, course_id: UUID, student: Identity, *, write: bool = False) -> tuple[Course, CourseEnrollment]:
    query = enrollments(student.user.id).where(Course.id == str(course_id))
    if write:
        # Serialize against the lecturer's course, enrollment and mission changes.
        allowed_courses = query.with_only_columns(Course.id)
        locked = db.scalar(update(Course).where(Course.id.in_(allowed_courses))
                           .values(updated_at=Course.updated_at).returning(Course.id))
        if locked is None:
            raise HTTPException(404, "Enrolled course not found.")
    row = db.execute(query).one_or_none()
    if row is None:
        raise HTTPException(404, "Enrolled course not found.")
    return row[0], row[1]


def visible_materials():
    return select(LearningMaterial).outerjoin(CourseTopic, CourseTopic.id == LearningMaterial.topic_id).where(
        LearningMaterial.student_visible.is_(True),
        CourseTopic.archived_at.is_(None),
    )
