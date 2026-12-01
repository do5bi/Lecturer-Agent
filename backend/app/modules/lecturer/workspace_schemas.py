from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator
from typing_extensions import Annotated


Appearance = Literal["system", "light", "dark"]
Category = Literal["recommendations", "mission_deadlines", "course_activity"]


class Preferences(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    appearance: Appearance = "system"
    recommendations: bool = True
    mission_deadlines: bool = True
    course_activity: bool = True
    sounds: bool = False


class PreferenceChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")

    appearance: Appearance = "system"
    recommendations: bool = Field(default=True, strict=True)
    mission_deadlines: bool = Field(default=True, strict=True)
    course_activity: bool = Field(default=True, strict=True)
    sounds: bool = Field(default=False, strict=True)


class ProfileChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]

    @field_validator("display_name")
    @classmethod
    def check_name(cls, value: str) -> str:
        if not all(character.isprintable() for character in value):
            raise ValueError("Use printable characters in your name.")
        return value


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: SecretStr = Field(min_length=12, max_length=128)
    confirmation: SecretStr = Field(min_length=12, max_length=128)


class NotificationItem(BaseModel):
    id: UUID
    course_id: UUID
    course_code: str
    category: Category
    title: str
    href: str
    created_at: AwareDatetime
    read_at: AwareDatetime | None


class NotificationPage(BaseModel):
    items: list[NotificationItem]
    total: int
    unread: int


class UnreadCount(BaseModel):
    unread: int


class ReadAll(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Keep items arriving after the latest displayed refresh unread.
    before: AwareDatetime | None = None
