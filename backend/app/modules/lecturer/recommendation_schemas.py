from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.lecturer.agent_schemas import AgentAnswer, Evidence
from app.modules.lecturer.course_schemas import InputModel, UtcDateTime


Priority = Literal["high", "medium", "low"]
Category = Literal["planning", "materials", "missions", "policies", "enrollments", "strategy"]
ReviewStatus = Literal["pending", "accepted", "dismissed", "resolved"]
Origin = Literal["evidence", "teaching_suggestion"]


class ReviewInput(InputModel):
    action: Literal["accept", "dismiss", "reopen"]
    revision: int = Field(ge=0, strict=True)


class ReviewEvent(BaseModel):
    status: ReviewStatus
    at: UtcDateTime


class RecommendationView(BaseModel):
    id: UUID
    course_id: UUID
    rule_id: str
    category: Category
    title: str
    description: str
    priority: Priority
    origin: Origin
    evidence: list[Evidence]
    action: str
    href: str
    status: ReviewStatus
    revision: int
    created_at: UtcDateTime
    updated_at: UtcDateTime
    resolved_at: UtcDateTime | None = None
    current: bool
    history: list[ReviewEvent] = Field(default_factory=list)
    analysis: AgentAnswer | None = None


class RecommendationList(BaseModel):
    course_id: UUID
    course_status: Literal["active", "archived"]
    analytics_available: Literal[False] = False
    evaluated_at: UtcDateTime
    recommendations: list[RecommendationView]


class RecommendationAnalysis(BaseModel):
    origin: Literal["ai_suggestion"] = "ai_suggestion"
    result: AgentAnswer
    reused: bool = False
