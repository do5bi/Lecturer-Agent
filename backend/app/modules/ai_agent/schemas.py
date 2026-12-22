from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.modules.ai_agent.provider import StudentReply

from app.modules.lecturer.course_schemas import UtcDateTime


class StudentAgentStatus(BaseModel):
    course_id: UUID
    state: Literal["unprovisioned", "active", "inactive"]
    agent_id: UUID | None = None
    created_at: UtcDateTime | None = None


class AgentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConversationInput(AgentInput):
    title: str = Field(default="Study session", min_length=1, max_length=120)
    context_id: UUID | None = None


class ConversationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    context_id: UUID | None
    created_at: UtcDateTime


class MessageInput(AgentInput):
    request_id: UUID
    message: str = Field(min_length=1, max_length=4000)


class Citation(BaseModel):
    id: str
    title: str
    location: str | None


class CheckQuestionView(BaseModel):
    question_id: str
    prompt: str
    options: list[str]


class TurnView(BaseModel):
    id: int
    question: str
    reply: StudentReply | None
    knowledge_basis: Literal["course_sources", "general_knowledge", "mixed", "guidance"] | None = None
    citations: list[Citation]
    created_at: UtcDateTime
    # Offered only in the reply to a new message and never stored: a suspicion is not evidence.
    check: CheckQuestionView | None = None


StudyStyle = Literal["examples", "concise", "step_by_step"]


class PreferenceView(AgentInput):
    study_style: StudyStyle | None = None
    collect_memory: StrictBool = True
    share_lecturer: StrictBool = False
    share_analytics: StrictBool = False


class PlanInput(AgentInput):
    context_id: UUID | None = None


class ObservationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    objective_id: UUID
    outcome: Literal["correct", "incorrect"]
    misconception_code: str | None
    observed_at: UtcDateTime
    provenance: Literal["live", "demo"]
    practice_plan_id: int | None


class MisconceptionView(BaseModel):
    objective_id: UUID
    code: str
    state: Literal["recurring", "resolved"]
    evidence_ids: list[int]
    provenance: Literal["live", "demo"]
    resolution_id: int | None = None
    practice_plan_id: int | None = None


class MemoryView(BaseModel):
    observations: list[ObservationView]
    misconceptions: list[MisconceptionView]
    next_before: int | None = None


class PlanItem(BaseModel):
    objective_id: UUID
    objective: str
    difficulty: Literal["foundational", "standard", "challenge"]
    activity: str
    activity_basis: Literal["ai_assisted", "standard"] = "standard"
    material_titles: list[str]
    evidence_ids: list[int]
    provenance: Literal["live", "demo"] | None


class PlanView(BaseModel):
    id: int
    created_at: UtcDateTime
    items: list[PlanItem]


class ConversationPage(BaseModel):
    items: list[ConversationView]
    next_after: UUID | None = None


class TurnPage(BaseModel):
    items: list[TurnView]
    next_before: int | None = None
