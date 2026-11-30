from typing import Literal, Protocol

from pydantic import BaseModel, Field


class LecturerAgentRequest(BaseModel):
    course_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=4000)
    system_instruction: str = ""
    context_json: str = ""


class LecturerAgentReply(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    provenance: Literal["demo", "provider_output"]
    evidence_refs: tuple[str, ...] = Field(default=(), max_length=20)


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
