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
class StudentAgentContracts:
    resolve_activity: ActivityResolver | None = None
    material_grants: MaterialGrants | None = None
    demo: bool = False
