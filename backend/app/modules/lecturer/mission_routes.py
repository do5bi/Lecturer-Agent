from datetime import UTC
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.integrations.student_delivery import cancel_delivery, deliver_mission, mission_progress

from app.api.auth import Lecturer, LecturerWrite
from app.core.database import DbSession
from app.core.identity import utc_now
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective
from app.modules.lecturer.course_routes import editable_course, owned_course
from app.modules.lecturer.course_schemas import CourseStatus, InputModel, ObjectiveView, UtcDateTime
from app.modules.lecturer.mission_models import LearningMission, MissionObjective


MissionStatus = Literal["draft", "published", "archived"]
router = APIRouter(prefix="/missions", tags=["Lecturer learning missions"], responses={
    401: {"description": "Session missing or expired"},
    403: {"description": "Lecturer role or valid request verification token required"},
    404: {"description": "Record absent or outside the lecturer's courses"},
    409: {"description": "Archived course or incompatible mission state"},
})


class MissionInput(InputModel):
    course_id: UUID
    topic_id: UUID | None = None
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    instructions: str = Field(default="", max_length=12000)
    objective_ids: list[UUID] = Field(default_factory=list, max_length=100)
    due_at: AwareDatetime | None = None

    @field_validator("objective_ids")
    @classmethod
    def validate_objectives(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Select each learning objective once.")
        return value


class MissionSummary(BaseModel):
    id: UUID
    course_id: UUID
    course_code: str
    course_name: str
    course_status: CourseStatus
    topic_id: UUID | None
    topic_title: str | None
    title: str
    status: MissionStatus
    due_at: UtcDateTime | None
    published_at: UtcDateTime | None
    created_at: UtcDateTime
    updated_at: UtcDateTime
    archived_at: UtcDateTime | None


class MissionDetail(MissionSummary):
    description: str
    instructions: str
    objectives: list[ObjectiveView]


def mission_scope(lecturer_id: str):
    return (
        select(LearningMission, Course, CourseTopic)
        .join(Course, LearningMission.course_id == Course.id)
        .outerjoin(CourseTopic, LearningMission.topic_id == CourseTopic.id)
        .where(Course.lecturer_id == lecturer_id)
    )


def get_mission(db: Session, mission_id: UUID, lecturer_id: str):
    row = db.execute(mission_scope(lecturer_id).where(LearningMission.id == str(mission_id))).one_or_none()
    if row is None:
        raise HTTPException(404, "Learning mission not found.")
    return row


def mission_summary(mission: LearningMission, course: Course, topic: CourseTopic | None) -> MissionSummary:
    return MissionSummary(
        id=mission.id, title=mission.title, status=mission.status,
        course_id=course.id, course_code=course.code, course_name=course.name, course_status=course.status,
        topic_id=mission.topic_id, topic_title=topic.title if topic else None,
        due_at=mission.due_at, published_at=mission.published_at,
        created_at=mission.created_at, updated_at=mission.updated_at, archived_at=mission.archived_at,
    )


def mission_objectives(db: Session, mission: LearningMission) -> list[LearningObjective]:
    return list(db.scalars(
        select(LearningObjective).join(MissionObjective, LearningObjective.id == MissionObjective.objective_id)
        .where(MissionObjective.mission_id == mission.id)
        .order_by(LearningObjective.created_at, LearningObjective.id)
    ))


def mission_detail(mission: LearningMission, course: Course, topic: CourseTopic | None, objectives: list[LearningObjective]) -> MissionDetail:
    return MissionDetail(
        **mission_summary(mission, course, topic).model_dump(), description=mission.description,
        instructions=mission.instructions, objectives=[ObjectiveView.model_validate(objective) for objective in objectives],
    )


def lock_mission(db: Session, mission_id: UUID, lecturer_id: str, destination: UUID | None = None):
    mission, course, _ = get_mission(db, mission_id, lecturer_id)
    source = UUID(course.id)
    # All course and course-plan mutations share the same lock. Order locks when moving drafts.
    locked = {key: editable_course(db, key, lecturer_id) for key in sorted({source, destination or source})}
    db.refresh(mission)
    if mission.course_id != str(source):
        raise HTTPException(409, "This mission moved to another course. Reload it before making changes.")
    return mission, locked[destination or source]


def resolve_plan(db: Session, course: Course, topic_id: str | None, objective_ids: list[str]):
    topic = db.get(CourseTopic, topic_id) if topic_id else None
    if topic_id and (topic is None or topic.course_id != course.id or topic.archived_at is not None):
        raise HTTPException(422, "Choose an active weekly topic from the selected course.")
    objectives = list(db.scalars(select(LearningObjective).where(
        LearningObjective.id.in_(objective_ids), LearningObjective.course_id == course.id,
        LearningObjective.archived_at.is_(None),
    ).order_by(LearningObjective.created_at, LearningObjective.id))) if objective_ids else []
    if len(objectives) != len(objective_ids):
        raise HTTPException(422, "Choose active learning objectives from the selected course.")
    return topic, objectives


def require_publishable(instructions: str, due_at) -> None:
    if not instructions.strip() or due_at is None:
        raise HTTPException(422, "Add instructions and a due date and time before publishing.")


def save_mission(db: Session, mission: LearningMission, course: Course, body: MissionInput) -> MissionDetail:
    topic, objectives = resolve_plan(db, course, str(body.topic_id) if body.topic_id else None, [str(key) for key in body.objective_ids])
    if mission.status == "published":
        require_publishable(body.instructions, body.due_at)
    if mission.id is not None:
        db.execute(delete(MissionObjective).where(MissionObjective.mission_id == mission.id))
    mission.course_id, mission.topic_id = course.id, topic.id if topic else None
    mission.title, mission.description, mission.instructions = body.title, body.description, body.instructions
    mission.due_at = body.due_at.astimezone(UTC).replace(tzinfo=None) if body.due_at else None
    mission.updated_at = utc_now()
    db.add(mission)
    db.flush()
    db.add_all(MissionObjective(mission_id=mission.id, course_id=course.id, objective_id=item.id) for item in objectives)
    if mission.status == "published":
        deliver_mission(db, mission)
    result = mission_detail(mission, course, topic, objectives)
    db.commit()
    return result


@router.get("", response_model=list[MissionSummary])
def list_missions(
    db: DbSession, lecturer: Lecturer, course_id: UUID | None = None, status: MissionStatus | None = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
):
    query = mission_scope(lecturer.user.id)
    if course_id:
        course = owned_course(db, course_id, lecturer.user.id)
        query = query.where(LearningMission.course_id == course.id)
    if status:
        query = query.where(LearningMission.status == status)
    if q and (term := q.strip()):
        query = query.where(LearningMission.title.icontains(term, autoescape=True))
    return [mission_summary(*row) for row in db.execute(query.order_by(LearningMission.updated_at.desc(), LearningMission.id))]


@router.post("", response_model=MissionDetail, status_code=201)
def create_mission(body: MissionInput, db: DbSession, lecturer: LecturerWrite):
    course = editable_course(db, body.course_id, lecturer.user.id)
    return save_mission(db, LearningMission(status="draft"), course, body)


class StudentMissionStatus(BaseModel):
    student: str
    status: Literal["assigned", "in_progress", "completed", "cancelled"]
    updated_at: UtcDateTime


class MissionProgress(BaseModel):
    counts: dict[str, int]
    students: list[StudentMissionStatus]


@router.get("/{mission_id}/progress", response_model=MissionProgress)
def read_mission_progress(mission_id: UUID, db: DbSession, lecturer: Lecturer):
    """Status per enrolled student for the current publication. No submission text."""
    mission, _, _ = get_mission(db, mission_id, lecturer.user.id)
    students = [StudentMissionStatus(student=name, status=state, updated_at=at)
                for name, state, at in mission_progress(db, mission)]
    counts = {state: sum(item.status == state for item in students)
              for state in ("assigned", "in_progress", "completed", "cancelled")}
    return MissionProgress(counts=counts, students=students)


@router.get("/{mission_id}", response_model=MissionDetail)
def read_mission(mission_id: UUID, db: DbSession, lecturer: Lecturer):
    mission, course, topic = get_mission(db, mission_id, lecturer.user.id)
    return mission_detail(mission, course, topic, mission_objectives(db, mission))


@router.put("/{mission_id}", response_model=MissionDetail)
def edit_mission(mission_id: UUID, body: MissionInput, db: DbSession, lecturer: LecturerWrite):
    mission, course = lock_mission(db, mission_id, lecturer.user.id, body.course_id)
    if mission.status == "archived":
        raise HTTPException(409, "Restore this mission before editing it.")
    if mission.status == "published" and mission.course_id != course.id:
        raise HTTPException(409, "Archive and restore this mission to draft before changing its course.")
    return save_mission(db, mission, course, body)


def transition(db: Session, mission_id: UUID, lecturer_id: str, target: MissionStatus) -> MissionDetail:
    mission, course = lock_mission(db, mission_id, lecturer_id)
    topic = db.get(CourseTopic, mission.topic_id) if mission.topic_id else None
    objectives = mission_objectives(db, mission)
    if mission.status != target:
        now = utc_now()
        if target == "published":
            if mission.status != "draft":
                raise HTTPException(409, "Restore this mission to draft before publishing it.")
            require_publishable(mission.instructions, mission.due_at)
            if (topic and topic.archived_at is not None) or any(item.archived_at is not None for item in objectives):
                raise HTTPException(422, "Update the mission to use active course plan items before publishing.")
            mission.published_at = now
        if target == "draft" and mission.status != "archived":
            raise HTTPException(409, "Only archived missions can be restored.")
        mission.status = target
        mission.archived_at = now if target == "archived" else None
        mission.updated_at = now
        if target == "published":
            deliver_mission(db, mission)
        elif target == "archived":
            cancel_delivery(db, mission)
    result = mission_detail(mission, course, topic, objectives)
    db.commit()
    return result


@router.post("/{mission_id}/publish", response_model=MissionDetail)
def publish_mission(mission_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return transition(db, mission_id, lecturer.user.id, "published")


@router.post("/{mission_id}/archive", response_model=MissionDetail)
def archive_mission(mission_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return transition(db, mission_id, lecturer.user.id, "archived")


@router.post("/{mission_id}/restore", response_model=MissionDetail)
def restore_mission(mission_id: UUID, db: DbSession, lecturer: LecturerWrite):
    return transition(db, mission_id, lecturer.user.id, "draft")
