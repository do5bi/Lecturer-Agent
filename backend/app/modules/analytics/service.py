"""Module 4 orchestration: load course data, run the deterministic engine, shape aggregate views."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import REPOSITORY_ROOT
from app.core.identity import utc_now
from app.modules.analytics import engine
from app.modules.analytics.adapters import active_students, course_consent, load_evidence, load_graph, sync_from_module3
from app.modules.analytics.models import AnalyticsConcept, AnalyticsEvidence, Intervention, InterventionTarget
from app.modules.lecturer.course_models import Course


ESTIMATE_NOTICE = ("Estimates from learning evidence, not official grades. They never indicate cheating, "
                   "intent, or ability. Verify a suspected gap with a fresh question before acting on it.")
PRIVACY_NOTICE = ("You see aggregates of students who chose to share. Private chats and "
                  "individual misconceptions stay with the student. Groups smaller than {n} are hidden.")


class AnalyticsSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LECTURER_AGENT_ANALYTICS_", env_file=REPOSITORY_ROOT / ".env",
                                      env_file_encoding="utf-8", extra="ignore")
    # 2 suits the three-student demo. Use 3 to 5 for real classes.
    min_group: int = Field(default=2, ge=1, le=50)


def cutoff_for(as_of: date | None) -> datetime:
    """`as_of` includes that whole UTC day. Without it, use the current time."""
    return datetime.combine(as_of, time()) + timedelta(days=1) if as_of else utc_now()


@dataclass
class CourseState:
    graph: engine.Graph
    evidence: list[engine.Evidence]
    enrolled: list[str]
    consent: dict[str, engine.Consent]
    view: engine.ClassView
    cutoff: datetime
    provenance: list[str]


def course_state(db: Session, course: Course, lecturer_id: str, cutoff: datetime, min_group: int) -> CourseState:
    sync_from_module3(db, lecturer_id, course.id)
    graph = load_graph(db, course.id)
    enrolled = active_students(db, course.id)
    evidence = load_evidence(db, course.id, enrolled)
    consent = course_consent(db, course.id, enrolled)
    view = engine.class_view(evidence, graph, enrolled, consent, cutoff, min_group)
    provenance = sorted(db.scalars(select(AnalyticsEvidence.provenance).where(
        AnalyticsEvidence.course_id == course.id).distinct()))
    return CourseState(graph, evidence, enrolled, consent, view, cutoff, provenance)


def concept_ref(graph: engine.Graph, concept_id: str) -> dict:
    return {"id": concept_id, "name": graph.name(concept_id)}


def summary(state: CourseState, course: Course) -> dict:
    view, graph = state.view, state.graph
    return {
        "course_id": course.id, "as_of": state.cutoff, "notice": ESTIMATE_NOTICE,
        "privacy": PRIVACY_NOTICE.format(n=view.min_group), "min_group": view.min_group,
        "data_provenance": state.provenance,
        "enrolled": view.enrolled, "sharing": view.sharing, "on_track": view.on_track,
        "need_support": view.need_support, "not_assessed": view.not_assessed,
        "concepts": [{"id": c.id, "name": c.name, **view.mastery[c.id]} for c in graph.concepts],
        "common_errors": [{"concept": concept_ref(graph, row["concept_id"]), "misconception": row["misconception"],
                           "label": engine.humanize(row["misconception"]), "students": row["students"]}
                          for row in view.common_errors],
        "root_causes": [{"kind": row["kind"], "prerequisite": concept_ref(graph, row["prerequisite_id"]),
                         "concept": concept_ref(graph, row["concept_id"]), "students": row["students"]}
                        for row in view.root_causes],
    }


def insight_views(state: CourseState) -> list[dict]:
    return [{"id": item.id, "kind": item.kind, "concept": concept_ref(state.graph, item.concept_id),
             "related_concept": concept_ref(state.graph, item.related_concept_id) if item.related_concept_id else None,
             "title": item.title, "evidence": item.evidence, "action": item.action, "students": item.students,
             "requires_approval": True}
            for item in engine.insights(state.view, state.graph)]


def knowledge_map(state: CourseState, course: Course) -> dict:
    view, graph = state.view, state.graph
    found = engine.insights(view, graph)
    nodes = []
    for concept in graph.concepts:
        errors = [row for row in view.common_errors if row["concept_id"] == concept.id]
        cause = next((row for row in view.root_causes if row["concept_id"] == concept.id), None)
        causes_for = [row for row in view.root_causes if row["prerequisite_id"] == concept.id]
        suggestion = next((item for item in found if item.related_concept_id == concept.id), None) \
            or next((item for item in found if item.concept_id == concept.id), None)
        nodes.append({
            "id": concept.id, "name": concept.name, **view.mastery[concept.id],
            "prerequisites": graph.prerequisites(concept.id),
            "top_error": {"label": engine.humanize(errors[0]["misconception"]), "students": errors[0]["students"]} if errors else None,
            "root_cause": {"kind": cause["kind"], "prerequisite": concept_ref(graph, cause["prerequisite_id"]),
                           "students": cause["students"]} if cause else None,
            "explains": [concept_ref(graph, row["concept_id"]) for row in causes_for],
            "suggestion": {"insight_id": suggestion.id, "action": suggestion.action} if suggestion else None,
        })
    return {"course_id": course.id, "as_of": state.cutoff, "notice": ESTIMATE_NOTICE,
            "verify_note": "A suspected gap is a hypothesis. Verify it with a fresh question before reteaching.",
            "data_provenance": state.provenance, "nodes": nodes,
            "edges": [{"from": before, "to": after} for before, after in graph.edges]}


def snapshots(db: Session, course: Course) -> list[dict]:
    first = db.scalar(select(func.min(AnalyticsEvidence.ts)).where(AnalyticsEvidence.course_id == course.id))
    first_day = (first or course.created_at).date()
    start = first_day - timedelta(days=first_day.weekday())  # Monday of the first week with evidence.
    return [{"label": f"Week {week}", "as_of": start + timedelta(days=7 * week - 1)} for week in (3, 7, 12)]


def approve(db: Session, course: Course, lecturer_id: str, insight_id: str, as_of: date | None,
            description: str | None, min_group: int) -> Intervention:
    cutoff = cutoff_for(as_of)
    state = course_state(db, course, lecturer_id, cutoff, min_group)
    insight = next((item for item in engine.insights(state.view, state.graph) if item.id == insight_id), None)
    if insight is None:
        raise HTTPException(409, "This suggestion is no longer current. Refresh the insights and try again.")
    existing = db.scalar(select(Intervention).where(Intervention.course_id == course.id,
                                                    Intervention.insight_id == insight_id,
                                                    Intervention.created_at == cutoff))
    if existing:
        return existing
    targets = engine.insight_targets(insight, state.view, state.evidence, cutoff, state.consent)
    if not targets:
        raise HTTPException(409, "No sharing students match this suggestion.")
    item = Intervention(course_id=course.id, concept_id=insight.concept_id, insight_id=insight.id,
                        description=(description or insight.action).strip(), approved_by=lecturer_id,
                        created_at=cutoff, approved_at=utc_now())
    db.add(item)
    db.flush()
    db.add_all(InterventionTarget(intervention_id=item.id, student_id=sid) for sid in targets)
    db.commit()
    return item


def intervention_view(db: Session, item: Intervention) -> dict:
    concept = db.get(AnalyticsConcept, item.concept_id)
    targets = db.scalar(select(func.count()).select_from(InterventionTarget)
                        .where(InterventionTarget.intervention_id == item.id))
    return {"id": item.id, "course_id": item.course_id, "concept": {"id": item.concept_id, "name": concept.name if concept else ""},
            "insight_id": item.insight_id, "description": item.description, "created_at": item.created_at,
            "approved_at": item.approved_at, "targets": targets}


def impact(db: Session, item: Intervention, as_of: date | None) -> dict:
    cutoff = cutoff_for(as_of)
    enrolled = set(active_students(db, item.course_id))
    targets = [sid for sid in db.scalars(select(InterventionTarget.student_id)
                                         .where(InterventionTarget.intervention_id == item.id)) if sid in enrolled]
    consent = course_consent(db, item.course_id, targets)
    sharing = [sid for sid in targets if consent.get(sid, engine.Consent()).share_progress]
    evidence = load_evidence(db, item.course_id, sharing)
    result = engine.impact(evidence, item.concept_id, sharing, item.created_at, cutoff)
    return {"intervention": intervention_view(db, item), "as_of": cutoff, **result}


def student_progress(db: Session, course: Course, student_id: str, cutoff: datetime) -> dict:
    graph = load_graph(db, course.id)
    own = engine.before(load_evidence(db, course.id, [student_id]), cutoff)
    scores = engine.student_mastery(own, graph).get(student_id, {c.id: None for c in graph.concepts})
    attempts = {c.id: sum(1 for item in own if item.concept_id == c.id) for c in graph.concepts}
    tips = []
    for cause in engine.root_causes(scores, graph):
        before, after = graph.name(cause.prerequisite_id), graph.name(cause.concept_id)
        tips.append(f"Try a few {before} questions first; they support {after}." if cause.kind == "likely_cause"
                    else f"Answer a fresh {before} question so your agent can tell whether it affects {after}.")
    provenance = sorted(db.scalars(select(AnalyticsEvidence.provenance).where(
        AnalyticsEvidence.course_id == course.id, AnalyticsEvidence.student_id == student_id).distinct()))
    return {"course_id": course.id, "as_of": cutoff, "status": engine.status(scores),
            "notice": "These are estimates from your practice, not grades. Only you see this view.",
            "data_provenance": provenance,
            "concepts": [{"id": c.id, "name": c.name, "mastery": None if scores[c.id] is None else round(scores[c.id], 3),
                          "level": engine.level(scores[c.id]), "attempts": attempts[c.id]} for c in graph.concepts],
            "suggestions": tips}
