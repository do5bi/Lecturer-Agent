from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.lecturer.course_schemas import InputModel, UtcDateTime


class ConversationTitle(InputModel):
    title: str = Field(min_length=1, max_length=120)


NEW_CONVERSATION_TITLE = "New conversation"


class AskAgent(InputModel):
    question: str = Field(min_length=1, max_length=4000)
    include_materials: bool = Field(default=False, strict=True)
    request_id: UUID | None = None


class RetryAgent(InputModel):
    request_id: UUID


class ConversationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    course_id: UUID
    title: str
    created_at: UtcDateTime
    updated_at: UtcDateTime


EvidenceKind = Literal["course", "topic", "objective", "roster", "student", "mission", "policy", "document"]


class Evidence(BaseModel):
    id: str
    kind: EvidenceKind
    title: str
    excerpt: str | None = None
    location: str | None = None
    href: str
    material_id: UUID | None = None
    file_type: str | None = None


class AgentAnswer(BaseModel):
    mode: Literal["evidence", "demo", "model", "provider_unavailable"]
    message: str
    evidence: list[Evidence]
    cited_ids: list[str] = Field(default_factory=list)
    limitations: list[str]
    insufficient_evidence: bool = False
    failure_code: str | None = None


class TurnView(BaseModel):
    id: UUID
    question: str
    created_at: UtcDateTime
    answer: AgentAnswer
    include_materials: bool = False
    conversation_title: str | None = None


class ConversationDetail(ConversationView):
    turns: list[TurnView]
    before: int | None


class AgentWorkspace(BaseModel):
    provider: Literal["evidence", "demo", "model"]
    conversations: list[ConversationView]
    next_offset: int | None
