"""Deterministic learning-analytics rules for Module 4.

Every number here is an estimate computed from learning evidence. It is not an
official grade, and no language model takes part in computing it. The functions
are pure: callers load evidence, consent and the concept graph, then pass them in.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal


DECAY = 0.8
MIN_ATTEMPTS = 2
STRONG = 0.75
WEAK = 0.50
ERROR_WINDOW = timedelta(days=21)
CAVEAT = ("Small sample. This is a demonstration of change in estimated mastery, not statistical proof, "
          "and it says nothing about a student's ability or intent.")

Level = Literal["strong", "developing", "weak", "not_assessed", "suppressed"]


@dataclass(frozen=True)
class Evidence:
    student_id: str
    concept_id: str
    source: str
    question_id: str
    correct: bool
    misconception: str | None
    ts: datetime


@dataclass(frozen=True)
class Concept:
    id: str
    name: str


@dataclass(frozen=True)
class Consent:
    share_progress: bool = False
    share_misconceptions: bool = False


@dataclass(frozen=True)
class RootCause:
    kind: Literal["likely_cause", "verify_first"]
    prerequisite_id: str
    concept_id: str


@dataclass
class Graph:
    concepts: list[Concept]
    edges: list[tuple[str, str]]  # (prerequisite_id, concept_id)

    def prerequisites(self, concept_id: str) -> list[str]:
        return [before for before, after in self.edges if after == concept_id]

    def name(self, concept_id: str) -> str:
        return next((item.name for item in self.concepts if item.id == concept_id), concept_id)


def mastery(evidence: Iterable[Evidence]) -> float | None:
    """Recency-weighted accuracy: newest attempt has weight 1, then 0.8, 0.64, ..."""
    ordered = sorted(evidence, key=lambda item: (item.ts, item.question_id), reverse=True)
    if len(ordered) < MIN_ATTEMPTS:
        return None
    weights = [DECAY ** rank for rank in range(len(ordered))]
    return sum(weight for weight, item in zip(weights, ordered) if item.correct) / sum(weights)


def level(value: float | None) -> Level:
    if value is None:
        return "not_assessed"
    if value >= STRONG:
        return "strong"
    return "weak" if value < WEAK else "developing"


def before(evidence: Iterable[Evidence], cutoff: datetime) -> list[Evidence]:
    return [item for item in evidence if item.ts < cutoff]


def student_mastery(evidence: Iterable[Evidence], graph: Graph) -> dict[str, dict[str, float | None]]:
    grouped: dict[tuple[str, str], list[Evidence]] = defaultdict(list)
    students: set[str] = set()
    for item in evidence:
        grouped[item.student_id, item.concept_id].append(item)
        students.add(item.student_id)
    return {student: {concept.id: mastery(grouped.get((student, concept.id), [])) for concept in graph.concepts}
            for student in students}


def status(concepts: Mapping[str, float | None]) -> Literal["need_support", "on_track", "not_assessed"]:
    assessed = [value for value in concepts.values() if value is not None]
    if not assessed:
        return "not_assessed"
    return "need_support" if any(value < WEAK for value in assessed) else "on_track"


def root_causes(concepts: Mapping[str, float | None], graph: Graph) -> list[RootCause]:
    found = []
    for concept in graph.concepts:
        value = concepts.get(concept.id)
        if value is None or value >= WEAK:
            continue
        for prerequisite in graph.prerequisites(concept.id):
            before_value = concepts.get(prerequisite)
            if before_value is None:
                found.append(RootCause("verify_first", prerequisite, concept.id))
            elif before_value < WEAK:
                found.append(RootCause("likely_cause", prerequisite, concept.id))
    return found


def suppress(count: int, min_group: int) -> int | None:
    """Hide small groups. An empty group reveals nobody, so zero is shown."""
    return None if 0 < count < min_group else count


@dataclass
class ClassView:
    enrolled: int
    sharing: int
    on_track: int | None
    need_support: int | None
    not_assessed: int | None
    mastery: dict[str, dict]
    common_errors: list[dict]
    root_causes: list[dict]
    min_group: int
    per_student: dict[str, dict[str, float | None]] = field(repr=False, default_factory=dict)
    per_student_causes: dict[str, list[RootCause]] = field(repr=False, default_factory=dict)


def class_view(evidence: Sequence[Evidence], graph: Graph, enrolled: Sequence[str],
               consent: Mapping[str, Consent], as_of: datetime, min_group: int) -> ClassView:
    """Aggregate estimates for one course at `as_of` (exclusive cutoff)."""
    enrolled_set = set(enrolled)
    visible = before([item for item in evidence if item.student_id in enrolled_set], as_of)
    progress_ids = {sid for sid in enrolled_set if consent.get(sid, Consent()).share_progress}
    error_ids = {sid for sid in enrolled_set if consent.get(sid, Consent()).share_misconceptions}

    scores = student_mastery([item for item in visible if item.student_id in progress_ids], graph)
    for sid in progress_ids:
        scores.setdefault(sid, {concept.id: None for concept in graph.concepts})
    statuses = {sid: status(values) for sid, values in scores.items()}
    need = suppress(sum(value == "need_support" for value in statuses.values()), min_group)
    track = suppress(sum(value == "on_track" for value in statuses.values()), min_group)
    unknown = suppress(sum(value == "not_assessed" for value in statuses.values()), min_group)
    if need is None:  # Otherwise the hidden group could be derived from the others.
        track = unknown = None

    concept_mastery = {}
    for concept in graph.concepts:
        values = [scores[sid][concept.id] for sid in scores if scores[sid][concept.id] is not None]
        if not values:
            concept_mastery[concept.id] = {"value": None, "level": "not_assessed", "assessed": 0}
        elif len(values) < min_group:
            concept_mastery[concept.id] = {"value": None, "level": "suppressed", "assessed": None}
        else:
            average = sum(values) / len(values)
            concept_mastery[concept.id] = {"value": round(average, 3), "level": level(average), "assessed": len(values)}

    window_start = as_of - ERROR_WINDOW
    error_students: dict[tuple[str, str], set[str]] = defaultdict(set)
    for item in visible:
        if item.misconception and item.student_id in error_ids and item.ts >= window_start:
            error_students[item.concept_id, item.misconception].add(item.student_id)
    errors = sorted(({"concept_id": concept, "misconception": label, "students": len(ids)}
                     for (concept, label), ids in error_students.items() if len(ids) >= min_group),
                    key=lambda row: (-row["students"], row["concept_id"], row["misconception"]))

    causes_by_student = {sid: root_causes(values, graph) for sid, values in scores.items()}
    cause_students: dict[RootCause, set[str]] = defaultdict(set)
    for sid, causes in causes_by_student.items():
        for cause in causes:
            cause_students[cause].add(sid)
    causes = sorted(({"kind": cause.kind, "prerequisite_id": cause.prerequisite_id, "concept_id": cause.concept_id,
                      "students": len(ids)} for cause, ids in cause_students.items() if len(ids) >= min_group),
                    key=lambda row: (row["kind"] != "likely_cause", -row["students"], row["concept_id"]))

    return ClassView(enrolled=len(enrolled_set), sharing=len(progress_ids), on_track=track, need_support=need,
                     not_assessed=unknown, mastery=concept_mastery, common_errors=errors, root_causes=causes,
                     min_group=min_group, per_student=scores, per_student_causes=causes_by_student)


def humanize(label: str) -> str:
    return label.replace("_", " ").replace("-", " ").strip().capitalize()


@dataclass(frozen=True)
class Insight:
    id: str
    kind: Literal["root_cause", "verify_first", "low_mastery", "common_error"]
    concept_id: str  # The concept an approved intervention targets.
    related_concept_id: str | None
    title: str
    evidence: str
    action: str
    students: int


def insights(view: ClassView, graph: Graph) -> list[Insight]:
    """Rule-based suggestions. Nothing is applied until a lecturer approves one."""
    found: list[Insight] = []
    explained: set[str] = set()
    for cause in view.root_causes:
        before_name, after_name = graph.name(cause["prerequisite_id"]), graph.name(cause["concept_id"])
        explained.add(cause["concept_id"])
        if cause["kind"] == "likely_cause":
            explained.add(cause["prerequisite_id"])  # The root-cause action already targets it.
            found.append(Insight(
                id=f"root_cause:{cause['prerequisite_id']}:{cause['concept_id']}", kind="root_cause",
                concept_id=cause["prerequisite_id"], related_concept_id=cause["concept_id"],
                title=f"{after_name} difficulty likely traces back to {before_name}",
                evidence=f"{cause['students']} sharing students are weak in both {after_name} and its prerequisite {before_name}.",
                action=(f"Assign a visual {before_name.lower()} mission before the next lecture, and verify "
                        f"{before_name} with a fresh question before repeating {after_name}."),
                students=cause["students"]))
        else:
            found.append(Insight(
                id=f"verify_first:{cause['prerequisite_id']}:{cause['concept_id']}", kind="verify_first",
                concept_id=cause["prerequisite_id"], related_concept_id=cause["concept_id"],
                title=f"Check {before_name} before reteaching {after_name}",
                evidence=f"{cause['students']} sharing students are weak in {after_name}, but {before_name} was never assessed for them.",
                action=f"Verify {before_name} with a fresh question first. The gap is suspected, not confirmed.",
                students=cause["students"]))
    for concept in graph.concepts:
        row = view.mastery[concept.id]
        if row["level"] != "weak" or concept.id in explained:
            continue
        weak = sum(1 for values in view.per_student.values()
                   if values.get(concept.id) is not None and values[concept.id] < WEAK)
        if weak < view.min_group:
            continue
        found.append(Insight(
            id=f"low_mastery:{concept.id}", kind="low_mastery", concept_id=concept.id, related_concept_id=None,
            title=f"Class mastery of {concept.name} is low",
            evidence=f"Estimated class mastery is {round(row['value'] * 100)}% across {row['assessed']} assessed students.",
            action=f"Assign a short guided {concept.name.lower()} practice mission before the next lecture.",
            students=weak))
    for error in view.common_errors:
        name = graph.name(error["concept_id"])
        found.append(Insight(
            id=f"common_error:{error['concept_id']}:{error['misconception']}", kind="common_error",
            concept_id=error["concept_id"], related_concept_id=None,
            title=f"Common error in {name}: {humanize(error['misconception'])}",
            evidence=f"{error['students']} sharing students showed this error in the last 21 days.",
            action=f"Open the next lecture with a worked {name.lower()} example that targets this error.",
            students=error["students"]))
    return found


def insight_targets(insight: Insight, view: ClassView, evidence: Sequence[Evidence], as_of: datetime,
                    consent: Mapping[str, Consent]) -> list[str]:
    """Students an approved insight applies to. Computed on the server, never sent to the browser."""
    if insight.kind in ("root_cause", "verify_first"):
        wanted = RootCause("likely_cause" if insight.kind == "root_cause" else "verify_first",
                           insight.concept_id, insight.related_concept_id or "")
        return sorted(sid for sid, causes in view.per_student_causes.items() if wanted in causes)
    if insight.kind == "low_mastery":
        return sorted(sid for sid, values in view.per_student.items()
                      if values.get(insight.concept_id) is not None and values[insight.concept_id] < WEAK)
    label = insight.id.split(":", 2)[2]
    start = as_of - ERROR_WINDOW
    return sorted({item.student_id for item in evidence
                   if item.concept_id == insight.concept_id and item.misconception == label and start <= item.ts < as_of
                   and consent.get(item.student_id, Consent()).share_misconceptions})


def normalized_gain(pre: float | None, post: float | None) -> float | None:
    if pre is None or post is None or pre >= 1:
        return None
    return (post - pre) / (1 - pre)


def impact(evidence: Sequence[Evidence], concept_id: str, targets: Sequence[str], started_at: datetime,
           as_of: datetime) -> dict:
    """Compare estimated mastery before an intervention with mastery on fresh questions after it."""
    rows = []
    for index, sid in enumerate(sorted(targets)):
        own = [item for item in evidence if item.student_id == sid]
        prior = [item for item in own if item.ts < started_at]
        seen = {item.question_id for item in prior}
        pre = mastery(item for item in prior if item.concept_id == concept_id)
        fresh = [item for item in own if item.concept_id == concept_id and started_at <= item.ts < as_of
                 and item.question_id not in seen]
        post = mastery(fresh)
        gain = normalized_gain(pre, post)
        rows.append({"label": f"Student {chr(65 + index) if index < 26 else index + 1}",
                     "pre": None if pre is None else round(pre, 3),
                     "post": None if post is None else round(post, 3),
                     "fresh_attempts": len(fresh),
                     "normalized_gain": None if gain is None else round(gain, 3)})
    paired = [row for row in rows if row["pre"] is not None and row["post"] is not None]
    pre_avg = sum(row["pre"] for row in paired) / len(paired) if paired else None
    post_avg = sum(row["post"] for row in paired) / len(paired) if paired else None
    gain = normalized_gain(pre_avg, post_avg)
    return {"students": rows, "paired": len(paired),
            "class_pre": None if pre_avg is None else round(pre_avg, 3),
            "class_post": None if post_avg is None else round(post_avg, 3),
            "normalized_gain": None if gain is None else round(gain, 3), "caveat": CAVEAT}
