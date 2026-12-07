from typing import Literal, Protocol

from pydantic import BaseModel, Field


class LecturerAgentRequest(BaseModel):
    course_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=4000)
    system_instruction: str = ""
    context_json: str = ""
    allowed_citation_ids: tuple[str, ...] = ()
    require_course_citation: bool = False
    native_chat: bool = False


class LecturerAgentReply(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    provenance: Literal["demo", "provider_output"]
    evidence_refs: tuple[str, ...] = Field(default=(), max_length=20)
    insufficient_evidence: bool = False
    limitations: list[str] = Field(default_factory=list, max_length=4)


class ProviderStatus(BaseModel):
    provider: Literal["evidence", "mock", "ollama", "model"]
    state: str
    model: str | None = None
    detail: str | None = None


class LecturerAgentProvider(Protocol):
    mode: Literal["demo", "model"]
    async def respond(self, request: LecturerAgentRequest) -> LecturerAgentReply: ...


class MockLecturerAgentProvider:
    """Deterministic development adapter. It accepts no credentials and performs no writes."""

    mode: Literal["demo", "model"] = "demo"

    async def respond(self, request: LecturerAgentRequest) -> LecturerAgentReply:
        return LecturerAgentReply(
            message="Demo response. A live provider can return course-scoped evidence here.",
            provenance="demo",
        )
