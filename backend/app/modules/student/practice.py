"""Fictional, server-scored practice catalog for the existing development course."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.ai_agent.learning import VerifiedAttempt, record_verified_attempt
from app.modules.lecturer.course_models import LearningObjective
from app.modules.student.schemas import Question, Quiz
from app.seed_development import DEMO_COURSE_ID, OBJECTIVES


QUIZ_ID = "0cd663fa-d586-421a-96cb-40cf67b55df1"


@dataclass(frozen=True)
class Item:
    question: Question
    correct: int
    explanation: str
    # Text of the NET302 learning objective this question checks. IDs differ per database.
    objective: str = ""
    # Wrong option index -> code from Module 3's MISCONCEPTION_CODES.
    misconceptions: dict[int, str] = field(default_factory=dict)


ITEMS = (
    Item(Question(id="network", prompt="Which address identifies the network containing 192.0.2.39/27?",
                  options=("192.0.2.0", "192.0.2.32", "192.0.2.39", "192.0.2.63")), 1,
         "A /27 has blocks of 32 addresses. The block containing .39 starts at .32.",
         objective=OBJECTIVES[0],
         misconceptions={0: "wrong_block_size", 2: "host_address_as_network", 3: "broadcast_as_network"}),
    Item(Question(id="broadcast", prompt="What is the broadcast address for 192.0.2.32/27?",
                  options=("192.0.2.32", "192.0.2.33", "192.0.2.62", "192.0.2.63")), 3,
         "The next block starts at .64. Its preceding address, .63, has every host bit set.",
         objective=OBJECTIVES[0],
         misconceptions={0: "network_as_broadcast", 1: "host_address_as_broadcast", 2: "host_address_as_broadcast"}),
    Item(Question(id="hosts", prompt="How many usable host addresses are in a traditional IPv4 /27 subnet?",
                  options=("16", "27", "30", "32")), 2,
         "Five host bits give 32 addresses. In this subnet the network and broadcast addresses are reserved.",
         objective=OBJECTIVES[1],
         misconceptions={0: "wrong_block_size", 1: "prefix_as_host_count", 3: "counts_reserved_addresses"}),
)


def catalog(course_id: str) -> list[Quiz]:
    if course_id != DEMO_COURSE_ID:
        return []
    return [Quiz(id=QUIZ_ID, title="Subnetting fundamentals",
                 instructions="Choose one answer for each question. Review the explanations after submitting.",
                 questions=[item.question for item in ITEMS])]


AGENT_NOT_ENABLED = "Provision the student agent first."


def record_evidence(db: Session, student_id: str, course_id: str, attempt_id: str, submitted_at: datetime,
                    answers: dict[str, int]) -> int:
    """Send each scored question to Module 3 inside the caller's transaction. Returns the number recorded.

    Nothing is sent when the student has not enabled the personal agent. Module 3 also skips
    students who turned memory off, and applies their analytics sharing choice.
    """
    texts = {item.objective for item in ITEMS if item.objective}
    objectives = dict(db.execute(select(LearningObjective.text, LearningObjective.id).where(
        LearningObjective.course_id == course_id, LearningObjective.archived_at.is_(None),
        LearningObjective.text.in_(texts))).all())
    recorded = 0
    for item in ITEMS:
        objective_id = objectives.get(item.objective)
        if objective_id is None:
            continue
        selected = answers[item.question.id]
        incorrect = selected != item.correct
        evidence = VerifiedAttempt(
            attempt_id=uuid5(UUID(attempt_id), item.question.id), objective_id=objective_id,
            outcome="incorrect" if incorrect else "correct",
            misconception_code=item.misconceptions.get(selected) if incorrect else None,
            observed_at=submitted_at.replace(tzinfo=UTC), provenance="demo",
            question_id=f"{QUIZ_ID}:{item.question.id}", source="practice",
        )
        try:
            if record_verified_attempt(db, student_id, course_id, "student_learning", evidence) is not None:
                recorded += 1
        except HTTPException as error:
            if error.status_code == 404 and error.detail == AGENT_NOT_ENABLED:
                return recorded
            raise
    return recorded
