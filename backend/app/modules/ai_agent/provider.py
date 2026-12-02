from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class Evidence(BaseModel):
    id: str
    title: str
    excerpt: str = Field(max_length=1800)
    location: str | None = None


class StudentPrompt(BaseModel):
    course_id: str
    question: str = Field(min_length=1, max_length=4000)
    sources: tuple[Evidence, ...] = Field(max_length=8)
    history: tuple[str, ...] = Field(max_length=3)
    preference: Literal["examples", "concise", "step_by_step"] | None = None


class StudentReply(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always", str_strip_whitespace=True)
    answer: str = Field(min_length=1, max_length=5000)
    citation_ids: tuple[str, ...] = Field(default=(), max_length=8)
    insufficient_evidence: bool
    provenance: Literal["demo", "provider_output", "deterministic"]


class StudentProvider(Protocol):
    async def respond(self, prompt: StudentPrompt) -> StudentReply: ...


class MockStudentProvider:
    async def respond(self, prompt: StudentPrompt) -> StudentReply:
        if not prompt.sources:
            return StudentReply(answer="No matching course evidence was available.", insufficient_evidence=True,
                                provenance="demo")
        source = prompt.sources[0]
        return StudentReply(answer=source.excerpt, citation_ids=(source.id,),
                            insufficient_evidence=False, provenance="demo")
