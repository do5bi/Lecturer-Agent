"""Module 2: one practice question that checks a suspected misconception, graded with its answer key.

Module 3 asks for a question through StudentAgentContracts.check_question after its classifier
suspects a misconception in a chat message. Only the graded answer becomes evidence, through
record_evidence, exactly like a practice quiz answer. The chat text and the suspicion are never sent here.
"""
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.ai_agent.contracts import CheckQuestion
from app.modules.ai_agent.learning import answered_question_ids
from app.modules.ai_agent.service import find_agent
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.student.models import PracticeAttempt
from app.modules.student.practice import QUIZZES, Item, catalog, record_evidence


def question_bank() -> list[tuple[str, Item]]:
    """Every practice question with its stable ID, in quiz order."""
    return [(f"{quiz_id}:{item.question.id}", item) for quiz_id, (_, items) in QUIZZES.items() for item in items]


def answered(db: Session, enrollment: CourseEnrollment) -> set[str]:
    done = set()
    for quiz_id, answers in db.execute(select(PracticeAttempt.quiz_id, PracticeAttempt.answers).where(
            PracticeAttempt.enrollment_id == enrollment.id)):
        done.update(f"{quiz_id}:{key}" for key in answers)
    agent = find_agent(db, enrollment.id)
    if agent is not None:
        done |= answered_question_ids(db, agent.id)
    return done


def pick_check_question(db: Session, enrollment: CourseEnrollment, code: str) -> CheckQuestion | None:
    """The first practice question the student has not answered whose wrong options test this code."""
    if not catalog(enrollment.course_id):
        return None
    done = answered(db, enrollment)
    for question_id, item in question_bank():
        if code in item.misconceptions.values() and question_id not in done:
            return CheckQuestion(question_id=question_id, prompt=item.question.prompt, options=item.question.options)
    return None


def find_item(question_id: str) -> tuple[str, Item]:
    for candidate, item in question_bank():
        if candidate == question_id:
            return candidate.split(":", 1)[0], item
    raise HTTPException(404, "Check question not found.")


def grade_check(db: Session, student_id: str, course_id: str, attempt_id: str, question_id: str, selected: int,
                answered_at: datetime) -> tuple[Item, bool]:
    """Grade one answer with the answer key and record it as practice evidence. Returns (item, recorded)."""
    quiz_id, item = find_item(question_id)
    if not 0 <= selected < len(item.question.options):
        raise HTTPException(422, "Choose one valid option.")
    try:
        recorded = record_evidence(db, student_id, course_id, attempt_id, answered_at,
                                   {item.question.id: selected}, quiz_id, (item,))
    except HTTPException as error:
        if error.status_code == 409:
            raise HTTPException(409, "This check question was already answered.") from None
        raise
    return item, recorded > 0
