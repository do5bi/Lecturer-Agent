from collections import defaultdict
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.identity import utc_now
from app.modules.ai_agent.contracts import StudentAgentContracts
from app.modules.ai_agent.provider import LearningSignal, PracticeTarget
from app.modules.ai_agent.models import LearningPlan, Observation, Preferences, StudentAgent
from app.modules.ai_agent.retrieval import granted_materials, objectives, topical_terms
from app.modules.ai_agent.schemas import AgentInput, MisconceptionView, PlanItem, PlanView, PreferenceView
from app.modules.ai_agent.service import active_agent
from app.modules.lecturer.agent_retrieval import rank, terms
from app.modules.lecturer.course_models import LearningObjective


# Controlled misconception vocabulary. Producers must use one of these codes so that
# consumers group the same error under one label. Add a code here before using it.
MISCONCEPTION_CODES = frozenset({
    "prefix_confusion",
    "prefix_to_mask_conversion",
    "wrong_block_size",
    "host_address_as_network",
    "broadcast_as_network",
    "network_as_broadcast",
    "host_address_as_broadcast",
    "prefix_as_host_count",
    "counts_reserved_addresses",
    "reversed_bit_order",
    "binary_place_value",
    "and_as_or",
    "mask_as_result",
    "private_range_confusion",
    "classful_assumption",
    "prefix_split_error",
    "octet_out_of_range",
    "octet_count_error",
})
ActivitySource = Literal["quiz", "assignment", "lab", "practice"]


class VerifiedAttempt(AgentInput):
    attempt_id: UUID
    objective_id: UUID
    outcome: Literal["correct", "incorrect"]
    misconception_code: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,63}$")
    observed_at: AwareDatetime
    provenance: Literal["demo", "live"]
    practice_plan_id: int | None = Field(default=None, gt=0)
    # Optional, so producers written before these fields keep working.
    question_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9:._-]{0,63}$")
    source: ActivitySource | None = None

    @field_validator("misconception_code")
    @classmethod
    def known_misconception(cls, value: str | None) -> str | None:
        if value is not None and value not in MISCONCEPTION_CODES:
            raise ValueError("Unknown misconception code. Add it to MISCONCEPTION_CODES first.")
        return value


def lock_agent(db: Session, agent_id: str) -> None:
    # Acquire the database writer lock on SQLite and a row lock elsewhere.
    db.execute(update(StudentAgent).where(StudentAgent.id == agent_id).values(id=StudentAgent.id))


def preferences(db: Session, agent_id: str) -> PreferenceView:
    row = db.get(Preferences, agent_id, populate_existing=True)
    return PreferenceView.model_validate(row, from_attributes=True) if row else PreferenceView()


def save_preferences(db: Session, agent_id: str, body: PreferenceView) -> PreferenceView:
    lock_agent(db, agent_id)
    row = db.get(Preferences, agent_id, populate_existing=True)
    if row is None:
        row = Preferences(agent_id=agent_id)
        db.add(row)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    row.updated_at = utc_now()
    return body


def record_verified_attempt(db: Session, student_id: str, course_id: str, source: Literal["student_learning"],
                            attempt: VerifiedAttempt) -> int | None:
    """Call from a trusted attempt service after verifying its subject and eligibility.

    The caller owns the transaction. Duplicate records, including erased ones, are idempotent.
    """
    if source != "student_learning":
        raise ValueError("Unknown learning observation source.")
    if attempt.outcome == "correct" and attempt.misconception_code is not None:
        raise ValueError("A correct attempt cannot declare a misconception.")
    timestamp = attempt.observed_at.astimezone(UTC).replace(tzinfo=None)
    if timestamp > utc_now():
        raise ValueError("Observation time must not be in the future.")
    agent, _, _ = active_agent(db, student_id, course_id)
    lock_agent(db, agent.id)
    agent, _, _ = active_agent(db, student_id, course_id)
    if not preferences(db, agent.id).collect_memory:
        return None
    objective_id = str(attempt.objective_id)
    if db.scalar(objectives(db, course_id).where(LearningObjective.id == objective_id)) is None:
        raise HTTPException(404, "Learning objective not found.")
    existing = db.scalar(select(Observation).where(
        Observation.agent_id == agent.id, Observation.source == source,
        Observation.attempt_id == str(attempt.attempt_id), Observation.objective_id == objective_id,
    ))
    if existing:
        if existing.outcome == "erased":
            return None
        if (existing.outcome, existing.misconception_code, existing.observed_at,
            existing.provenance, existing.practice_plan_id, existing.question_id, existing.activity_source) != (
            attempt.outcome, attempt.misconception_code, timestamp, attempt.provenance, attempt.practice_plan_id,
            attempt.question_id, attempt.source,
        ):
            raise HTTPException(409, "Attempt already recorded with different evidence.")
        return existing.id
    if attempt.practice_plan_id is not None:
        plan = db.scalar(select(LearningPlan).where(LearningPlan.id == attempt.practice_plan_id,
                                                    LearningPlan.agent_id == agent.id))
        if (plan is None or timestamp < plan.created_at
                or not any(item["objective_id"] == objective_id for item in plan.items)):
            raise HTTPException(404, "Practice plan for this observation was not found.")
    row = Observation(agent_id=agent.id, objective_id=objective_id, source=source,
                      attempt_id=str(attempt.attempt_id), outcome=attempt.outcome,
                      misconception_code=attempt.misconception_code, observed_at=timestamp,
                      provenance=attempt.provenance, practice_plan_id=attempt.practice_plan_id,
                      question_id=attempt.question_id, activity_source=attempt.source)
    db.add(row)
    invalidate_plans(db, agent.id)
    db.flush()
    return row.id


def answered_question_ids(db: Session, agent_id: str) -> set[str]:
    """Question IDs this agent already holds a graded answer for, so a check question is not repeated."""
    return set(db.scalars(select(Observation.question_id).where(
        Observation.agent_id == agent_id, Observation.question_id.is_not(None), Observation.outcome != "erased",
    )))


def erase_observation(db: Session, agent_id: str, observation_id: int) -> None:
    lock_agent(db, agent_id)
    row = db.scalar(select(Observation).where(Observation.id == observation_id, Observation.agent_id == agent_id))
    if row is None:
        raise HTTPException(404, "Learning observation not found.")
    row.outcome = "erased"
    row.misconception_code = None
    row.practice_plan_id = None
    row.observed_at = datetime(1970, 1, 1)
    invalidate_plans(db, agent_id)


def invalidate_plans(db: Session, agent_id: str) -> None:
    db.execute(update(LearningPlan).where(
        LearningPlan.agent_id == agent_id, LearningPlan.stale.is_(False),
    ).values(stale=True))


def observations(db: Session, agent_id: str, course_id: str):
    return select(Observation).where(
        Observation.agent_id == agent_id, Observation.outcome != "erased",
        Observation.objective_id.in_(objectives(db, course_id).with_only_columns(
            LearningObjective.id,
        )),
    )


def detected_misconceptions(rows: list[Observation]) -> list[MisconceptionView]:
    result = {}
    pending = defaultdict(list)
    for row in sorted(rows, key=lambda item: (item.observed_at, item.id)):
        objective = (row.objective_id, row.provenance)
        if row.outcome == "correct":
            for key in [key for key in pending if key[:2] == objective]:
                pending[key].clear()
                if key in result and result[key].state == "recurring":
                    result[key] = result[key].model_copy(update={"state": "resolved", "resolution_id": row.id,
                                                               "practice_plan_id": row.practice_plan_id})
        elif row.misconception_code:
            key = (*objective, row.misconception_code)
            pending[key].append(row.id)
            if len(pending[key]) >= 2:
                result[key] = MisconceptionView(objective_id=row.objective_id, code=row.misconception_code,
                                               state="recurring", evidence_ids=pending[key][-10:],
                                               provenance=row.provenance)
    return list(result.values())


def recent_learning(db: Session, agent_id: str, course_id: str):
    rows = db.scalars(observations(db, agent_id, course_id).order_by(Observation.id.desc()).limit(300)).all()
    live_objectives = {row.objective_id for row in rows if row.provenance == "live"}
    rows = [row for row in rows if row.provenance == "live" or row.objective_id not in live_objectives]
    recent = defaultdict(list)
    recurring = defaultdict(list)
    for row in sorted(rows, key=lambda item: (item.observed_at, item.id), reverse=True):
        if len(recent[row.objective_id]) < 3:
            recent[row.objective_id].append(row)
    for item in detected_misconceptions(rows):
        if item.state == "recurring":
            recurring[str(item.objective_id)].append(item.code)
    return recent, recurring


def learning_context(db: Session, agent_id: str, course_id: str, question: str = ""):
    prefs = preferences(db, agent_id)
    if not prefs.collect_memory:
        return prefs.study_style, ()
    recent, recurring = recent_learning(db, agent_id, course_id)
    if not recent:
        return prefs.study_style, ()
    related = topical_terms(question)
    course_objectives = db.scalars(objectives(db, course_id).where(LearningObjective.id.in_(recent))
                                   .order_by(LearningObjective.id)).all()
    matched = sorted((obj for obj in course_objectives if related & topical_terms(obj.text)),
                     key=lambda obj: -rank(related, obj.text))
    return prefs.study_style, tuple(
        LearningSignal(objective=obj.text[:250], recent_outcomes=tuple(row.outcome for row in recent[obj.id]),
                       recurring_misconceptions=tuple(recurring[obj.id][:3]))
        for obj in matched[:4]
    )


def plan_inputs(db: Session, agent_id: str, course_id: str):
    prefs = preferences(db, agent_id)
    recent, recurring = (recent_learning(db, agent_id, course_id) if prefs.collect_memory
                         else (defaultdict(list), defaultdict(list)))
    course_objectives = db.scalars(objectives(db, course_id).order_by(LearningObjective.id).limit(200)).all()
    course_objectives.sort(key=lambda obj: -sum(row.outcome == "incorrect" for row in recent[obj.id]))
    items, targets = [], []
    for obj in course_objectives[:5]:
        evidence = recent[obj.id]
        difficulty = "standard"
        if evidence and evidence[0].outcome == "incorrect":
            difficulty = "foundational"
        elif len(evidence) >= 2 and all(row.outcome == "correct" for row in evidence[:2]):
            difficulty = "challenge"
        items.append({"objective_id": obj.id, "difficulty": difficulty,
                      "evidence_ids": [row.id for row in evidence],
                      "provenance": evidence[0].provenance if evidence else None})
        targets.append(PracticeTarget(
            objective=obj.text[:250], difficulty=difficulty,
            recent_outcomes=tuple(row.outcome for row in evidence),
            recurring_misconceptions=tuple(recurring[obj.id][:3]),
        ))
    if not items:
        raise HTTPException(409, "Add a course learning objective before generating a plan.")
    return items, tuple(targets), prefs.study_style


PRACTICE = {
    "foundational": "Explain the objective in your own words, then apply it to one simple example.",
    "standard": "Create two examples for this objective and explain the reasoning for each.",
    "challenge": "Apply this objective to an unfamiliar case and explain how you would verify your result.",
}


def plan_view(db: Session, plan: LearningPlan, enrollment, contracts: StudentAgentContracts) -> PlanView:
    current = {item.id: item for item in db.scalars(objectives(db, enrollment.course_id).where(
        LearningObjective.id.in_([item["objective_id"] for item in plan.items]),
    ))}
    materials = granted_materials(db, enrollment, contracts)
    items = []
    for item in plan.items:
        objective = current.get(item["objective_id"])
        if objective is None:
            continue
        words = terms(objective.text)
        ranked = sorted(((rank(words, material.title, material.description), material.title)
                         for material in materials), reverse=True)
        activity = item.get("activity", PRACTICE[item["difficulty"]])
        items.append(PlanItem(**{**item, "activity": activity}, objective=objective.text,
                              material_titles=[title for score, title in ranked[:3] if score]))
    return PlanView(id=plan.id, items=items, created_at=plan.created_at)
