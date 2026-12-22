from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from json import dumps
import re
from time import perf_counter

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.identity import utc_now
from app.modules.lecturer.agent_schemas import AgentAnswer, Evidence
from app.modules.lecturer.agent_service import answer_question, unavailable_answer
from app.modules.lecturer.course_models import Course
from app.modules.lecturer.recommendation_models import TeachingRecommendation
from app.modules.lecturer.recommendation_rules import (
    PRIORITY_ORDER, RULES, Candidate, CourseRecords, collect_records, course_scope, evaluate,
)
from app.modules.lecturer.recommendation_schemas import RecommendationAnalysis, RecommendationList, RecommendationView, ReviewInput


NEXT_STATUS = {
    "pending": {"accept": "accepted", "dismiss": "dismissed"},
    "accepted": {"dismiss": "dismissed"},
    "dismissed": {"reopen": "pending"},
}
ANALYSIS_REQUEST = (
    "What concrete classroom activity follows from the eligible evidence? Give one suggestion "
    "with a teacher action and a way to check understanding."
)
ANALYSIS_INSTRUCTION = (
    " This is a recommendation review for the lecturer. Suggest only teacher-led, ungraded activities or preparation. "
    "Do not recommend using AI for students or changing any AI setting. Official quizzes and examinations always disable AI. "
    "Do not mention any student or invent learner outcomes, attendance, grades, performance, statistics, or a deadline. "
    "Start the answer with 'Suggestion:' and give two short sentences. Name a specific concept or work item from the eligible source. "
    "Describe what the lecturer can prepare or demonstrate, then give a concrete way to check understanding. "
    "Do not repeat the question. Cite an eligible recommendation source. Policy is background context."
)
ANALYSIS_LIMITS = ["This analysis uses course records only, not student performance, submissions, attendance or engagement "
                   "data. Class-level estimates from students who chose to share are in Learning Analytics.",
                   "The lecturer makes all decisions. Official assessment AI restrictions stay in effect."]
UNSUPPORTED_ANALYSIS = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:%|percent|students? (?:failed|passed|submitted|completed|attended))"
    r"|\b(?:enable|allow|permit|use)\s+(?:student\s+)?AI\b.{0,45}\b(?:official quiz|exam|midterm|final)"
    r"|\b(?:official quiz|exam|midterm|final)\b.{0,45}\b(?:enable|allow|permit|use)\s+(?:student\s+)?AI\b",
    re.IGNORECASE,
)


@dataclass
class Evaluation:
    records: CourseRecords
    now: datetime
    candidates: dict[str, Candidate]
    rows: dict[str, TeachingRecommendation]
    evaluation_ms: float


def inspect(db: Session, course: Course, *, now=None) -> Evaluation:
    now = now if now is not None else utc_now()
    records = collect_records(db, course)
    start = perf_counter()
    candidates = {item.id: item for item in evaluate(records, now)}
    milliseconds = (perf_counter() - start) * 1000
    rows = {row.id: row for row in db.scalars(select(TeachingRecommendation).where(
        TeachingRecommendation.course_id == course.id, TeachingRecommendation.lecturer_id == course.lecturer_id
    ))}
    return Evaluation(records, now, candidates, rows, milliseconds)


def lock_course(db: Session, course: Course) -> Course:
    """Serialize per-course reconciliation and review writes."""
    course_id, lecturer_id = course.id, course.lecturer_id
    db.rollback()
    sqlite = db.bind.dialect.name == "sqlite"
    if sqlite:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    query = select(Course).where(Course.id == course_id, Course.lecturer_id == lecturer_id)
    current = db.scalar(query if sqlite else query.with_for_update())
    if current is None:
        raise HTTPException(404, "Course not found.")
    if current.status == "archived":
        raise HTTPException(409, "Restore this course to change its recommendations.")
    return current


def transition(row: TeachingRecommendation, status: str, now) -> None:
    row.status = status
    row.revision += 1
    row.updated_at = now
    row.resolved_at = now if status == "resolved" else None
    row.history = [*row.history[-24:], {"status": status, "at": now.isoformat()}]


def reconcile(db: Session, evaluation: Evaluation) -> None:
    course, now = evaluation.records.course, evaluation.now
    for identifier, candidate in evaluation.candidates.items():
        row = evaluation.rows.get(identifier)
        if row is None:
            row = TeachingRecommendation(
                id=identifier, course_id=course.id, lecturer_id=course.lecturer_id, rule_id=candidate.rule_id,
                priority=candidate.priority, fingerprint=candidate.fingerprint, status="pending", revision=0,
                created_at=now, updated_at=now, history=[{"status": "pending", "at": now.isoformat()}],
            )
            db.add(row)
            evaluation.rows[identifier] = row
        elif row.status == "resolved":
            transition(row, "pending", now)
            row.analysis = None
    for identifier, row in evaluation.rows.items():
        if identifier not in evaluation.candidates and row.status != "resolved":
            transition(row, "resolved", now)
            row.analysis = None


def policy_source(evaluation: Evaluation) -> Evidence:
    course = evaluation.records.course
    values = [f"{item.activity.value.replace('_', ' ')}: {item.effective.level.value.replace('_', ' ')}"
              for item in evaluation.records.policies.policies]
    return Evidence(kind="policy", id=f"policy:{course.id}", title="Effective course AI policies",
                    excerpt="; ".join(values), href=f"/lecturer/policies?course_id={course.id}")


def analysis_context(evaluation: Evaluation, candidate: Candidate):
    source = policy_source(evaluation)
    evidence = [*candidate.evidence, source]
    digest = sha256(dumps([item.model_dump(mode="json") for item in evidence], sort_keys=True).encode()).hexdigest()
    return evidence, digest


def cached_analysis(row: TeachingRecommendation | None, key: str, evidence: list[Evidence]) -> AgentAnswer | None:
    cached = row.analysis if row else None
    if not cached or cached.get("key") != key:
        return None
    return AgentAnswer.model_validate({**cached["result"], "evidence": evidence})


def view(evaluation: Evaluation, identifier: str) -> RecommendationView:
    course = evaluation.records.course
    candidate, row = evaluation.candidates.get(identifier), evaluation.rows.get(identifier)
    if candidate is None and row is None:
        raise HTTPException(404, "Recommendation not found.")
    rule_id = candidate.rule_id if candidate else row.rule_id
    rule = RULES[rule_id]
    stale = course.status == "active" and candidate is None
    resumed = candidate is not None and row is not None and row.status == "resolved"
    status = "resolved" if stale else "pending" if resumed or row is None else row.status
    if candidate:
        title, detail, href, evidence = candidate.title, candidate.description, candidate.href, candidate.evidence
        analysis = None
        if row and row.analysis and not resumed:
            analysis_evidence, digest = analysis_context(evaluation, candidate)
            analysis = cached_analysis(row, digest, analysis_evidence)
    else:
        title = rule.title
        detail = ("This course is archived. The last saved review remains available." if course.status == "archived"
                  else "This evidence condition is no longer present in the current course records.")
        evidence = [course_scope(course, detail)]
        href, analysis = evidence[0].href, None
    return RecommendationView(
        id=identifier, course_id=course.id, rule_id=rule_id, category=rule.category, title=title, description=detail,
        priority=candidate.priority if candidate else row.priority, origin=rule.origin, evidence=evidence,
        action=rule.action, href=href, status=status, current=candidate is not None,
        revision=row.revision if row else 0, history=row.history if row else [],
        created_at=row.created_at if row else evaluation.now, updated_at=row.updated_at if row else evaluation.now,
        resolved_at=None if resumed or row is None else row.resolved_at,
        analysis=analysis,
    )


def directory(evaluation: Evaluation) -> RecommendationList:
    records = [view(evaluation, identifier) for identifier in dict.fromkeys([*evaluation.candidates, *evaluation.rows])]
    records.sort(key=lambda item: (not item.current, PRIORITY_ORDER[item.priority], item.origin == "teaching_suggestion",
                                  item.rule_id, item.title.casefold(), str(item.id)))
    return RecommendationList(course_id=evaluation.records.course.id, course_status=evaluation.records.course.status,
                              evaluated_at=evaluation.now, recommendations=records)


def apply_review(db: Session, course: Course, identifier: str, body: ReviewInput) -> RecommendationView:
    evaluation = inspect(db, lock_course(db, course))
    if identifier not in evaluation.candidates and identifier not in evaluation.rows:
        raise HTTPException(404, "Recommendation not found.")
    reconcile(db, evaluation)
    row = evaluation.rows[identifier]
    if row.revision != body.revision:
        raise HTTPException(409, "This recommendation changed. Refresh before reviewing it.")
    next_status = NEXT_STATUS.get(row.status, {}).get(body.action)
    if next_status is None:
        raise HTTPException(409, "This review action is no longer available.")
    transition(row, next_status, evaluation.now)
    result = view(evaluation, identifier)
    db.commit()
    return result


def analyze(db: Session, course: Course, identifier: str, provider, disconnected) -> RecommendationAnalysis:
    if course.status == "archived":
        raise HTTPException(409, "Restore this course before requesting AI analysis.")
    evaluation = inspect(db, course)
    candidate = evaluation.candidates.get(identifier)
    if candidate is None:
        view(evaluation, identifier)
        raise HTTPException(409, "This recommendation is no longer current.")
    evidence, digest = analysis_context(evaluation, candidate)
    row = evaluation.rows.get(identifier)
    if ready := cached_analysis(row, digest, evidence):
        return RecommendationAnalysis(result=ready, reused=True)
    if provider is None:
        return RecommendationAnalysis(result=unavailable_answer(
            evidence, ANALYSIS_LIMITS, detail="Local inference is disabled. Check the Lecturer Agent connection.",
            code="disabled",
        ))
    course_id = course.id
    db.commit()
    evidence_ids = tuple(item.id for item in candidate.evidence)
    answer = answer_question(provider, course_id, ANALYSIS_REQUEST, [], evidence, ANALYSIS_LIMITS,
                             disconnected, extra_instruction=ANALYSIS_INSTRUCTION, required_citations=evidence_ids)
    if answer.mode == "provider_unavailable":
        return RecommendationAnalysis(result=answer)
    if (not set(answer.cited_ids).intersection(evidence_ids)
            or " ".join(answer.message.casefold().split()).strip(".?") == ANALYSIS_REQUEST.casefold().strip(".?")
            or UNSUPPORTED_ANALYSIS.search(answer.message)):
        return RecommendationAnalysis(result=unavailable_answer(
            evidence, ANALYSIS_LIMITS, detail="The model did not return a supported teaching suggestion.", code="invalid_reply",
        ))

    fresh = inspect(db, lock_course(db, course))
    current = fresh.candidates.get(identifier)
    if current is None or analysis_context(fresh, current)[1] != digest:
        raise HTTPException(409, "The course evidence changed. Refresh and request analysis again.")
    row = fresh.rows.get(identifier)
    if answer.mode == "model" and row is not None and row.status != "resolved":
        row.analysis = {"key": digest, "result": answer.model_dump(mode="json", exclude={"evidence"})}
        db.commit()
    return RecommendationAnalysis(result=answer)
