from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.integrations.student_delivery import deliver_enrollment

from app.api.auth import Lecturer, LecturerWrite
from app.core.database import DbSession
from app.core.identity import User, utc_now
from app.modules.lecturer.course_models import Course, LearningObjective
from app.modules.lecturer.course_routes import editable_course, owned_course
from app.modules.lecturer.course_schemas import CourseStatus, InputModel, ObjectiveView, UtcDateTime
from app.modules.lecturer.enrollment_models import CourseEnrollment, EnrollmentEvent, new_enrollment


router = APIRouter(prefix="/enrollments", tags=["Lecturer student management"], responses={
    401: {"description": "Session missing or expired"},
    403: {"description": "Lecturer role or valid request verification token required"},
    404: {"description": "Record absent or outside the lecturer's courses"},
    409: {"description": "Archived course, duplicate enrollment, or ineligible restoration"},
})
EnrollmentStatus = Literal["active", "removed"]


class EnrollmentInput(InputModel):
    course_id: UUID
    student_id: UUID


class CandidateInput(InputModel):
    course_id: UUID
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+$")


class StudentIdentity(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    display_name: str
    email: str


class EnrollmentView(BaseModel):
    id: UUID
    student: StudentIdentity
    course_id: UUID
    course_name: str
    course_code: str
    course_status: CourseStatus
    status: EnrollmentStatus
    enrolled_at: UtcDateTime
    updated_at: UtcDateTime
    removed_at: UtcDateTime | None


class CandidateView(BaseModel):
    student: StudentIdentity
    enrollment_id: UUID | None
    enrollment_status: EnrollmentStatus | None


class HistoryView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: Literal["enrolled", "removed", "restored"]
    occurred_at: UtcDateTime


class ProfileView(EnrollmentView):
    objectives: list[ObjectiveView]
    history: list[HistoryView]


def owned_enrollments(lecturer_id: str):
    return (
        select(CourseEnrollment, Course, User)
        .join(Course, CourseEnrollment.course_id == Course.id)
        .join(User, CourseEnrollment.student_id == User.id)
        .where(Course.lecturer_id == lecturer_id, User.role == "student")
    )


def get_enrollment(db: Session, lecturer_id: str, enrollment_id: UUID):
    row = db.execute(owned_enrollments(lecturer_id).where(CourseEnrollment.id == str(enrollment_id))).one_or_none()
    if row is None:
        raise HTTPException(404, "Enrollment not found.")
    return row


def enrollment_view(item: CourseEnrollment, course: Course, student: User) -> EnrollmentView:
    return EnrollmentView(
        id=item.id, student=StudentIdentity.model_validate(student), course_id=course.id,
        course_name=course.name, course_code=course.code, course_status=course.status,
        status=item.status, enrolled_at=item.enrolled_at, updated_at=item.updated_at, removed_at=item.removed_at,
    )


@router.get("", response_model=list[EnrollmentView])
def list_enrollments(
    db: DbSession, lecturer: Lecturer, course_id: UUID | None = None, status: EnrollmentStatus | None = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
):
    query = owned_enrollments(lecturer.user.id)
    if course_id is not None:
        course = owned_course(db, course_id, lecturer.user.id)
        query = query.where(CourseEnrollment.course_id == course.id)
    if status:
        query = query.where(CourseEnrollment.status == status)
    if q and (term := q.strip()):
        query = query.where(or_(User.display_name.icontains(term, autoescape=True), User.email.icontains(term, autoescape=True)))
    return [enrollment_view(*row) for row in db.execute(query.order_by(User.display_name, Course.code, CourseEnrollment.id))]


@router.post("/lookup", response_model=CandidateView)
def find_candidate(body: CandidateInput, db: DbSession, lecturer: LecturerWrite):
    course = owned_course(db, body.course_id, lecturer.user.id)
    if course.status != "active":
        raise HTTPException(409, "Restore this course before enrolling students.")
    candidate = db.scalar(select(User).where(User.email == body.email.lower(), User.role == "student", User.is_active.is_(True)))
    if candidate is None:
        raise HTTPException(404, "No active student account matches that email.")
    existing = db.scalar(select(CourseEnrollment).where(
        CourseEnrollment.course_id == course.id, CourseEnrollment.student_id == candidate.id,
    ))
    return CandidateView(
        student=StudentIdentity.model_validate(candidate),
        enrollment_id=existing.id if existing else None,
        enrollment_status=existing.status if existing else None,
    )


@router.post("", response_model=EnrollmentView, status_code=201)
def enroll_student(body: EnrollmentInput, db: DbSession, lecturer: LecturerWrite):
    course = editable_course(db, body.course_id, lecturer.user.id)
    student = db.get(User, str(body.student_id))
    if student is None or student.role != "student" or not student.is_active:
        raise HTTPException(422, "Choose an active student account.")
    item, event = new_enrollment(course.id, student.id)
    try:
        db.add(item)
        db.flush()
        db.add(event)
        deliver_enrollment(db, item)
        result = enrollment_view(item, course, student)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This student already has an enrollment. Open their profile to manage it.") from exc
    return result


@router.get("/{enrollment_id}", response_model=ProfileView)
def student_profile(enrollment_id: UUID, db: DbSession, lecturer: Lecturer):
    item, course, student = get_enrollment(db, lecturer.user.id, enrollment_id)
    objectives = db.scalars(select(LearningObjective).where(
        LearningObjective.course_id == course.id, LearningObjective.archived_at.is_(None),
    ).order_by(LearningObjective.created_at, LearningObjective.id)).all()
    events = db.scalars(select(EnrollmentEvent).where(
        EnrollmentEvent.enrollment_id == item.id,
    ).order_by(EnrollmentEvent.occurred_at.desc(), EnrollmentEvent.id.desc())).all()
    return ProfileView(
        **enrollment_view(item, course, student).model_dump(),
        objectives=[ObjectiveView.model_validate(objective) for objective in objectives],
        history=[HistoryView.model_validate(event) for event in events],
    )


def change_enrollment(enrollment_id: UUID, db: Session, lecturer_id: str, status: EnrollmentStatus) -> EnrollmentView:
    item, course, student = get_enrollment(db, lecturer_id, enrollment_id)
    locked_course = editable_course(db, UUID(course.id), lecturer_id)
    db.refresh(item)
    db.refresh(student)
    if item.status != status:
        if status == "active" and (student.role != "student" or not student.is_active):
            raise HTTPException(409, "The student account must be active to restore enrollment.")
        now = utc_now()
        item.status = status
        item.updated_at = now
        item.removed_at = now if status == "removed" else None
        db.add(EnrollmentEvent(enrollment_id=item.id, occurred_at=now, action="removed" if status == "removed" else "restored"))
        if status == "active":
            deliver_enrollment(db, item)
    result = enrollment_view(item, locked_course, student)
    db.commit()
    return result


@router.post("/{enrollment_id}/remove", response_model=EnrollmentView)
def remove_enrollment(enrollment_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return change_enrollment(enrollment_id, db, lecturer.user.id, "removed")


@router.post("/{enrollment_id}/restore", response_model=EnrollmentView)
def restore_enrollment(enrollment_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return change_enrollment(enrollment_id, db, lecturer.user.id, "active")
