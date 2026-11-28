from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator


Semester = Literal["Semester 1", "Semester 2", "Summer"]
CourseStatus = Literal["active", "archived"]


def with_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


UtcDateTime = Annotated[datetime, AfterValidator(with_utc)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CourseInput(InputModel):
    name: str = Field(min_length=2, max_length=160)
    code: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{1,23}$")
    description: str = Field(default="", max_length=4000)
    semester: Semester
    academic_year: str = Field(pattern=r"^[1-9]\d{3}/[1-9]\d{3}$")

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value):
        return value.strip().upper() if isinstance(value, str) and value.isascii() else value

    @field_validator("academic_year")
    @classmethod
    def validate_academic_year(cls, value: str) -> str:
        start, end = map(int, value.split("/"))
        if end != start + 1:
            raise ValueError("Academic year must span two consecutive years.")
        return value


class TopicInput(InputModel):
    title: str = Field(min_length=2, max_length=160)
    week: int = Field(ge=1, le=53, strict=True)
    content: str = Field(default="", max_length=6000)


class ObjectiveInput(InputModel):
    text: str = Field(min_length=3, max_length=1000)


class RecordView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    created_at: UtcDateTime
    updated_at: UtcDateTime
    archived_at: UtcDateTime | None


class CourseView(RecordView):
    lecturer_id: str
    name: str
    code: str
    description: str
    semester: Semester
    academic_year: str
    status: CourseStatus


class TopicView(RecordView):
    course_id: str
    title: str
    week: int
    content: str


class ObjectiveView(RecordView):
    course_id: str
    text: str


class CourseDetailView(CourseView):
    topics: list[TopicView]
    objectives: list[ObjectiveView]
