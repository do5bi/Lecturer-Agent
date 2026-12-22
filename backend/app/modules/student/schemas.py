from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.modules.lecturer.course_schemas import InputModel, UtcDateTime
from app.modules.lecturer.policy_schemas import Assistance


class CourseSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    description: str
    semester: str
    academic_year: str


class Topic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    week: int
    content: str


class Resource(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    topic_id: str | None
    title: str
    description: str
    file_type: str
    original_filename: str
    size_bytes: int
    uploaded_at: UtcDateTime


class CourseDetail(CourseSummary):
    revision_assistance: Assistance
    topics: list[Topic]
    objectives: list[str]
    materials: list[Resource]


class MissionSnapshot(BaseModel):
    title: str
    description: str
    instructions: str
    topic_id: str | None
    due_at: UtcDateTime
    objectives: list[str]


class Mission(MissionSnapshot):
    id: str
    course_id: str
    state: Literal["assigned", "in_progress", "completed", "cancelled"]
    published_at: UtcDateTime
    started_at: UtcDateTime | None
    completed_at: UtcDateTime | None
    cancelled_at: UtcDateTime | None


class MissionDetail(Mission):
    materials: list[Resource]
    submission: str | None


class Submission(InputModel):
    response: str = Field(min_length=1, max_length=12000)


class Question(BaseModel):
    id: str
    prompt: str
    options: tuple[str, ...]


class Quiz(BaseModel):
    id: str
    title: str
    instructions: str
    provenance: Literal["demo"] = "demo"
    questions: list[Question]


class AnswerSheet(InputModel):
    attempt_id: UUID
    answers: dict[str, StrictInt] = Field(min_length=1, max_length=30)


class QuestionFeedback(BaseModel):
    question: Question
    selected: int
    correct: int
    explanation: str


class Attempt(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    quiz_id: str
    score: int
    total: int
    feedback: list[QuestionFeedback]
    submitted_at: UtcDateTime
    provenance: Literal["demo"] = "demo"


class CheckAnswer(InputModel):
    attempt_id: UUID
    question_id: str = Field(min_length=3, max_length=120, pattern=r"^[0-9a-f-]{36}:[a-z0-9-]+$")
    selected: StrictInt


class CheckResult(BaseModel):
    question_id: str
    selected: int
    correct: int
    is_correct: bool
    explanation: str
    # False when the personal agent is off or the student turned learning memory off.
    recorded: bool
    provenance: Literal["demo"] = "demo"


class Dashboard(BaseModel):
    courses: list[CourseSummary]
    missions: list[Mission]
    upcoming_missions: list[Mission]
    recent_materials: list[tuple[str, Resource]]
    pending: int
    completed: int
    practice_attempts: int
