"""In-process integration boundaries for the shared application."""

from collections.abc import Callable, Collection
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.policy_schemas import Activity


DEMO_COURSE_ID = "4e865cb6-3fbd-46c6-a3d1-31787a6de725"
DEMO_STUDENT_EMAIL = "student-agent@example.test"


@dataclass(frozen=True)
class ActivityContext:
    activity: Activity
    revision: str


# Resolve a server-owned activity record for this enrollment. The opaque ID
# supplied by the browser is only a lookup key. Return None for unknown scope.
ActivityResolver = Callable[[Session, CourseEnrollment, str | None], ActivityContext | None]
MaterialGrants = Callable[[Session, CourseEnrollment], Collection[str]]


@dataclass(frozen=True)
class CheckQuestion:
    """One graded practice question, without its answer key."""
    question_id: str
    prompt: str
    options: tuple[str, ...]


# Return an unanswered practice question whose wrong options test this misconception code,
# or None. The last argument holds the numeric values (prefixes, addresses, masks, numbers)
# that the conversation and the reply already mentioned, never chat text: skip any question
# whose answer or whose prefix or address is among them. The caller grades nothing: the
# practice service owns the answer key.
CheckQuestionPicker = Callable[[Session, CourseEnrollment, str, frozenset[str]], CheckQuestion | None]


@dataclass(frozen=True)
class StudentAgentContracts:
    resolve_activity: ActivityResolver | None = None
    material_grants: MaterialGrants | None = None
    check_question: CheckQuestionPicker | None = None
    demo: bool = False
