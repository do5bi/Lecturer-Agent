import re
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class Evidence(BaseModel):
    id: str
    title: str
    excerpt: str = Field(max_length=1800)
    location: str | None = None


class HistoryTurn(BaseModel):
    question: str = Field(max_length=500)
    answer: str | None = Field(default=None, max_length=700)


class LearningSignal(BaseModel):
    objective: str = Field(max_length=250)
    recent_outcomes: tuple[Literal["correct", "incorrect"], ...] = Field(max_length=3)
    recurring_misconceptions: tuple[str, ...] = Field(default=(), max_length=3)


class PracticeTarget(LearningSignal):
    difficulty: Literal["foundational", "standard", "challenge"]


class StudentPrompt(BaseModel):
    course_id: str
    question: str = Field(min_length=1, max_length=4000)
    sources: tuple[Evidence, ...] = Field(max_length=8)
    history: tuple[HistoryTurn, ...] = Field(max_length=3)
    learning_signals: tuple[LearningSignal, ...] = Field(default=(), max_length=4)
    practice_targets: tuple[PracticeTarget, ...] = Field(default=(), max_length=5)
    preference: Literal["examples", "concise", "step_by_step"] | None = None
    # Server-computed subnet values (see subnet_facts.py). They hold no student text.
    computed_facts: tuple[str, ...] = Field(default=(), max_length=8)
    # Set on the one retry after a reply contradicted computed_facts.
    fact_retry: bool = False


class StudentReply(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always", str_strip_whitespace=True)
    answer: str = Field(min_length=1, max_length=5000)
    citation_ids: tuple[str, ...] = Field(default=(), max_length=8)
    insufficient_evidence: bool
    provenance: Literal["demo", "provider_output", "deterministic"]


# No authoritative student announcement or exam-calendar feed is wired.
ASSESSMENT = r"(?:exam(?:ination)?s?|midterms?|finals?|quiz(?:zes)?|assessments?|tests?)"
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*"
OFFICIAL_DETAILS = re.compile(
    rf"\b{ASSESSMENT}\b.{{0,55}}\b(?:dates?|scheduled|schedules?|times?|venues?|locations?|"
    rf"tomorrow|today|on\s+\w+day|at\s+\d|\d{{1,2}}\s+{MONTH}|{MONTH}\s+\d{{1,2}}|\d{{1,2}}[/-]\d{{1,2}})\b"
    rf"|\b(?:when|where|dates?|schedules?|what\s+time)\b.{{0,55}}\b{ASSESSMENT}\b"
    r"|\b(?:announcements?|(?:lecturer|instructor|professor)\s+(?:said|announced|posted|confirmed))\b"
    r"|(?:موعد|تاريخ|متى).{0,40}(?:الامتحان|الاختبار)|(?:إعلان|اعلان).{0,30}(?:المحاضر|المدرس)",
    re.IGNORECASE | re.DOTALL,
)
INLINE_CITATION = re.compile(r"\[(?:S\d+|source\s+\d+|(?:topic|material|course|objective):[^\]]+)\]", re.IGNORECASE)
OFFICIAL_DETAILS_REPLY = "I can’t verify official exam dates or lecturer announcements here. Check the official course channel."


def official_details(text: str) -> bool:
    return bool(OFFICIAL_DETAILS.search(text))


class StudentProvider(Protocol):
    async def respond(self, prompt: StudentPrompt) -> StudentReply: ...


class MockStudentProvider:
    async def respond(self, prompt: StudentPrompt) -> StudentReply:
        if prompt.practice_targets:
            answer = "\n".join(f"{i}. Practice explaining this objective with a worked example."
                               for i, _ in enumerate(prompt.practice_targets, 1))
            return StudentReply(answer=answer, insufficient_evidence=True, provenance="demo")
        if not prompt.sources:
            return StudentReply(answer="Hello! I can help you study a concept or work through a practice example.",
                                insufficient_evidence=True, provenance="demo")
        source = prompt.sources[0]
        return StudentReply(answer=source.excerpt, citation_ids=(source.id,),
                            insufficient_evidence=False, provenance="demo")
