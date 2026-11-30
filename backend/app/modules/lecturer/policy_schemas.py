from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.lecturer.course_schemas import CourseStatus, InputModel, UtcDateTime


class Activity(StrEnum):
    LECTURE_REVISION = "lecture_revision"
    INDIVIDUAL_ASSIGNMENTS = "individual_assignments"
    GROUP_PROJECTS = "group_projects"
    PRACTICE_QUIZZES = "practice_quizzes"
    OFFICIAL_QUIZZES = "official_quizzes"
    MIDTERM_EXAMINATIONS = "midterm_examinations"
    FINAL_EXAMINATIONS = "final_examinations"
    POST_ASSESSMENT_REVIEW = "post_assessment_review"


class Assistance(StrEnum):
    FULL = "full_assistance"
    HINTS = "guided_hints"
    CONCEPTUAL = "conceptual_guidance"
    DISABLED = "disabled"


class ConfirmPolicy(InputModel):
    confirmed: Literal[True] = Field(description="Explicit lecturer approval for the requested change.")

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value: object) -> object:
        if value is not True:
            raise ValueError("Explicitly confirm the policy change.")
        return value


class PolicyInput(ConfirmPolicy):
    level: Assistance
    explanation: str = Field(default="", max_length=2000)
    instructions: str = Field(default="", max_length=4000)


class CreatePolicy(PolicyInput):
    activity: Activity


class UpdatePolicy(PolicyInput):
    revision: int = Field(ge=0, strict=True)


class EffectivePolicy(BaseModel):
    level: Assistance
    reason: Literal["configured", "recommended", "unconfigured", "protected_assessment", "archived_course"]


class PolicyView(BaseModel):
    course_id: UUID
    activity: Activity
    protected_assessment: bool
    recommended_level: Assistance | None
    configured_level: Assistance | None
    explanation: str
    instructions: str
    updated_at: UtcDateTime | None
    revision: int
    effective: EffectivePolicy


class CoursePolicies(BaseModel):
    course_id: UUID
    course_status: CourseStatus
    policies: list[PolicyView]
