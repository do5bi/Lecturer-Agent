"""Module 4 HTTP API. Lecturer routes return aggregates only; the student route returns the caller's own data."""

from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.auth import CurrentIdentity, Lecturer, LecturerWrite
from app.core.database import DbSession
from app.modules.analytics import service
from app.modules.analytics.adapters import sync_from_module3
from app.modules.analytics.models import Intervention
from app.modules.lecturer.course_models import Course
from app.modules.lecturer.course_routes import owned_course
from app.modules.lecturer.enrollment_models import CourseEnrollment


ERRORS = {401: {"description": "Session missing or expired"},
          403: {"description": "Wrong role or missing request verification token"},
          404: {"description": "Record absent or outside the caller's courses"}}
router = APIRouter(prefix="/analytics", tags=["Learning analytics (Module 4)"], responses=ERRORS)
student_router = APIRouter(prefix="/student", tags=["Learning analytics (Module 4)"], responses=ERRORS)
AsOf = Annotated[date | None, Query(description="Replay the estimates as of the end of this UTC day.")]


def settings() -> service.AnalyticsSettings:
    return service.AnalyticsSettings()


Config = Annotated[service.AnalyticsSettings, Depends(settings)]


def utc_json(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds") + "Z"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: utc_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [utc_json(item) for item in value]
    return value


def state_for(db, course_id: UUID, lecturer, as_of: date | None, config):
    course = owned_course(db, course_id, lecturer.user.id)
    return course, service.course_state(db, course, lecturer.user.id, service.cutoff_for(as_of), config.min_group)


@router.get("/courses/{course_id}/snapshots")
def course_snapshots(course_id: UUID, db: DbSession, lecturer: Lecturer):
    return utc_json(service.snapshots(db, owned_course(db, course_id, lecturer.user.id)))


@router.get("/courses/{course_id}/summary")
def course_summary(course_id: UUID, db: DbSession, lecturer: Lecturer, config: Config, as_of: AsOf = None):
    course, state = state_for(db, course_id, lecturer, as_of, config)
    return utc_json(service.summary(state, course))


@router.get("/courses/{course_id}/knowledge-map")
def course_knowledge_map(course_id: UUID, db: DbSession, lecturer: Lecturer, config: Config, as_of: AsOf = None):
    course, state = state_for(db, course_id, lecturer, as_of, config)
    return utc_json(service.knowledge_map(state, course))


@router.get("/courses/{course_id}/insights")
def course_insights(course_id: UUID, db: DbSession, lecturer: Lecturer, config: Config, as_of: AsOf = None):
    course, state = state_for(db, course_id, lecturer, as_of, config)
    return utc_json({"course_id": course.id, "as_of": state.cutoff, "notice": service.ESTIMATE_NOTICE,
                     "insights": service.insight_views(state)})


@router.get("/courses/{course_id}/interventions")
def course_interventions(course_id: UUID, db: DbSession, lecturer: Lecturer):
    course = owned_course(db, course_id, lecturer.user.id)
    items = db.scalars(select(Intervention).where(Intervention.course_id == course.id)
                       .order_by(Intervention.created_at.desc(), Intervention.approved_at.desc()))
    return utc_json([service.intervention_view(db, item) for item in items])


class ApprovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: UUID
    insight_id: str = Field(min_length=3, max_length=200)
    as_of: date | None = None
    description: str | None = Field(default=None, max_length=500)


@router.post("/interventions", status_code=201, responses={409: {"description": "Suggestion no longer current"}})
def approve_intervention(body: ApprovalInput, db: DbSession, lecturer: LecturerWrite, config: Config):
    course = owned_course(db, body.course_id, lecturer.user.id)
    if course.status != "active":
        raise HTTPException(409, "Restore the archived course before approving interventions.")
    item = service.approve(db, course, lecturer.user.id, body.insight_id, body.as_of, body.description, config.min_group)
    return utc_json(service.intervention_view(db, item))


@router.get("/interventions/{intervention_id}/impact")
def intervention_impact(intervention_id: UUID, db: DbSession, lecturer: Lecturer, as_of: AsOf = None):
    item = db.scalar(select(Intervention).join(Course, Course.id == Intervention.course_id).where(
        Intervention.id == str(intervention_id), Course.lecturer_id == lecturer.user.id))
    if item is None:
        raise HTTPException(404, "Intervention not found.")
    # Refresh the Module 3 cache, so fresh attempts count even if no other analytics view synced first.
    sync_from_module3(db, lecturer.user.id, item.course_id)
    return utc_json(service.impact(db, item, as_of))


@student_router.get("/courses/{course_id}/progress")
def own_progress(course_id: UUID, db: DbSession, identity: CurrentIdentity, as_of: AsOf = None):
    """For Module 2: the signed-in student's own estimates. The student ID comes from the session."""
    if identity.user.role != "student":
        raise HTTPException(403, "A student account is required.")
    course = db.scalar(select(Course).join(CourseEnrollment, CourseEnrollment.course_id == Course.id).where(
        Course.id == str(course_id), CourseEnrollment.student_id == identity.user.id,
        CourseEnrollment.status == "active"))
    if course is None:
        raise HTTPException(404, "Course not found.")
    # Refresh the Module 3 cache first, so the student sees their latest attempts without waiting for
    # the lecturer. The snapshot applies the same consent rules as the lecturer view.
    sync_from_module3(db, course.lecturer_id, course.id)
    return utc_json(service.student_progress(db, course, identity.user.id, service.cutoff_for(as_of)))
