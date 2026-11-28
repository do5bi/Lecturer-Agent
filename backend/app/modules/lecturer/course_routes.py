from typing import Annotated, TypeVar
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import Lecturer, LecturerWrite
from app.core.database import DbSession
from app.core.identity import utc_now
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective
from app.modules.lecturer.course_schemas import (
    CourseDetailView, CourseInput, CourseStatus, CourseView, ObjectiveInput, ObjectiveView,
    Semester, TopicInput, TopicView,
)


router = APIRouter(prefix="/courses", tags=["Lecturer courses"], responses={
    401: {"description": "Session missing or expired"},
    403: {"description": "Lecturer role or valid request verification token required"},
    404: {"description": "Record absent or outside the lecturer's courses"},
    409: {"description": "Archived record or conflicting course offering"},
})
Item = TypeVar("Item", CourseTopic, LearningObjective)


def course_scope(course_id: UUID, lecturer_id: str):
    return Course.id == str(course_id), Course.lecturer_id == lecturer_id


def owned_course(db: Session, course_id: UUID, lecturer_id: str) -> Course:
    course = db.scalar(select(Course).where(*course_scope(course_id, lecturer_id)))
    if course is None:
        raise HTTPException(404, "Course not found.")
    return course


def editable_course(db: Session, course_id: UUID, lecturer_id: str) -> Course:
    # Take the write lock before editing a course or any of its children. An archive
    # winning the race makes this update return no row.
    course = db.scalar(
        update(Course).where(*course_scope(course_id, lecturer_id), Course.status == "active")
        .values(updated_at=utc_now()).returning(Course)
    )
    if course is None:
        owned_course(db, course_id, lecturer_id)
        raise HTTPException(409, "Restore the archived course before making changes.")
    return course


def commit_course(db: Session, course: Course) -> Course:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "A course with this code already exists for the selected term.") from exc
    db.refresh(course)
    return course


def change_course_status(db: Session, course_id: UUID, lecturer_id: str, status: CourseStatus) -> Course:
    now = utc_now()
    result = db.scalar(
        update(Course).where(*course_scope(course_id, lecturer_id), Course.status != status)
        .values(status=status, archived_at=now if status == "archived" else None, updated_at=now)
        .returning(Course)
    )
    if result is None:
        return owned_course(db, course_id, lecturer_id)
    return commit_course(db, result)


def item_for_write(
    db: Session, model: type[Item], course_id: UUID, item_id: UUID, lecturer_id: str, *,
    include_archived: bool = False,
) -> Item:
    course = editable_course(db, course_id, lecturer_id)
    item = db.scalar(select(model).where(model.course_id == course.id, model.id == str(item_id)))
    if item is None:
        raise HTTPException(404, "Course item not found.")
    if item.archived_at is not None and not include_archived:
        raise HTTPException(409, "Restore the archived item before editing it.")
    return item


def save_item(db: Session, item: Item) -> Item:
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def change_item_archive(db: Session, item: Item, archived: bool) -> Item:
    if (item.archived_at is not None) != archived:
        item.archived_at = utc_now() if archived else None
    return save_item(db, item)


@router.get("", response_model=list[CourseView])
def list_courses(
    db: DbSession, lecturer: Lecturer,
    q: Annotated[str | None, Query(max_length=120)] = None,
    semester: Semester | None = None, status: CourseStatus | None = None,
):
    query = select(Course).where(Course.lecturer_id == lecturer.user.id)
    if q and (term := q.strip()):
        query = query.where(or_(
            Course.name.icontains(term, autoescape=True), Course.code.icontains(term, autoescape=True),
            Course.description.icontains(term, autoescape=True),
        ))
    if semester:
        query = query.where(Course.semester == semester)
    if status:
        query = query.where(Course.status == status)
    return db.scalars(query.order_by(Course.updated_at.desc(), Course.id)).all()


@router.post("", response_model=CourseView, status_code=201)
def create_course(body: CourseInput, db: DbSession, lecturer: LecturerWrite):
    record = Course(lecturer_id=lecturer.user.id, **body.model_dump())
    db.add(record)
    return commit_course(db, record)


@router.get("/{course_id}", response_model=CourseDetailView)
def read_course(course_id: UUID, db: DbSession, lecturer: Lecturer):
    record = owned_course(db, course_id, lecturer.user.id)
    topics = db.scalars(
        select(CourseTopic).where(CourseTopic.course_id == record.id)
        .order_by(CourseTopic.week, CourseTopic.created_at, CourseTopic.id)
    ).all()
    objectives = db.scalars(
        select(LearningObjective).where(LearningObjective.course_id == record.id)
        .order_by(LearningObjective.created_at, LearningObjective.id)
    ).all()
    return CourseDetailView(
        **CourseView.model_validate(record).model_dump(),
        topics=[TopicView.model_validate(topic) for topic in topics],
        objectives=[ObjectiveView.model_validate(objective) for objective in objectives],
    )


@router.put("/{course_id}", response_model=CourseView)
def edit_course(course_id: UUID, body: CourseInput, db: DbSession, lecturer: LecturerWrite):
    record = editable_course(db, course_id, lecturer.user.id)
    for field, value in body.model_dump().items():
        setattr(record, field, value)
    return commit_course(db, record)


@router.post("/{course_id}/archive", response_model=CourseView)
def archive_course(course_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return change_course_status(db, course_id, lecturer.user.id, "archived")


@router.post("/{course_id}/restore", response_model=CourseView)
def restore_course(course_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return change_course_status(db, course_id, lecturer.user.id, "active")


@router.post("/{course_id}/topics", response_model=TopicView, status_code=201)
def create_topic(course_id: UUID, body: TopicInput, db: DbSession, lecturer: LecturerWrite):
    course = editable_course(db, course_id, lecturer.user.id)
    return save_item(db, CourseTopic(course_id=course.id, **body.model_dump()))


@router.put("/{course_id}/topics/{topic_id}", response_model=TopicView)
def edit_topic(course_id: UUID, topic_id: UUID, body: TopicInput, db: DbSession, lecturer: LecturerWrite):
    topic = item_for_write(db, CourseTopic, course_id, topic_id, lecturer.user.id)
    topic.title, topic.week, topic.content = body.title, body.week, body.content
    return save_item(db, topic)


@router.post("/{course_id}/topics/{topic_id}/archive", response_model=TopicView)
def archive_topic(course_id: UUID, topic_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return change_item_archive(db, item_for_write(db, CourseTopic, course_id, topic_id, lecturer.user.id, include_archived=True), True)


@router.post("/{course_id}/topics/{topic_id}/restore", response_model=TopicView)
def restore_topic(course_id: UUID, topic_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return change_item_archive(db, item_for_write(db, CourseTopic, course_id, topic_id, lecturer.user.id, include_archived=True), False)


@router.post("/{course_id}/objectives", response_model=ObjectiveView, status_code=201)
def create_objective(course_id: UUID, body: ObjectiveInput, db: DbSession, lecturer: LecturerWrite):
    course = editable_course(db, course_id, lecturer.user.id)
    return save_item(db, LearningObjective(course_id=course.id, text=body.text))


@router.put("/{course_id}/objectives/{objective_id}", response_model=ObjectiveView)
def edit_objective(course_id: UUID, objective_id: UUID, body: ObjectiveInput, db: DbSession, lecturer: LecturerWrite):
    item = item_for_write(db, LearningObjective, course_id, objective_id, lecturer.user.id)
    item.text = body.text
    return save_item(db, item)


@router.post("/{course_id}/objectives/{objective_id}/archive", response_model=ObjectiveView)
def archive_objective(course_id: UUID, objective_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return change_item_archive(db, item_for_write(db, LearningObjective, course_id, objective_id, lecturer.user.id, include_archived=True), True)


@router.post("/{course_id}/objectives/{objective_id}/restore", response_model=ObjectiveView)
def restore_objective(course_id: UUID, objective_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return change_item_archive(db, item_for_write(db, LearningObjective, course_id, objective_id, lecturer.user.id, include_archived=True), False)
