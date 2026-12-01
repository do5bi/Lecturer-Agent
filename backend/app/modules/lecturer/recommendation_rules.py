from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from json import dumps
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select

from app.modules.lecturer.agent_schemas import Evidence
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.material_models import LearningMaterial
from app.modules.lecturer.mission_models import LearningMission, MissionObjective
from app.modules.lecturer.policy_schemas import CoursePolicies
from app.modules.lecturer.policy_service import list_policies
from app.modules.lecturer.recommendation_schemas import Category, Origin, Priority


DRAFT_WINDOW = timedelta(days=7)
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass(frozen=True)
class Rule:
    category: Category
    title: str
    action: str
    origin: Origin = "evidence"


RULES = {
    "planning.no_objectives": Rule("planning", "Define course learning objectives", "Add measurable objectives in the course plan."),
    "planning.no_topics": Rule("planning", "Plan weekly teaching topics", "Add the weekly topics you intend to cover."),
    "materials.none": Rule("materials", "Prepare the first learning material", "Add a resource to the course library."),
    "materials.topic_gap": Rule("materials", "Link material to a weekly topic", "Link an existing resource or upload one for this topic."),
    "missions.draft_due": Rule("missions", "Review a draft mission deadline", "Review the planned deadline and publish only when the mission is ready."),
    "missions.topic_gap": Rule("missions", "Review a topic without a mission", "Decide whether this topic would benefit from a learning mission."),
    "missions.objective_gap": Rule("missions", "Link a mission to an objective", "Review the mission and associate a relevant active course objective."),
    "policies.review_defaults": Rule("policies", "Review course-specific AI settings", "Review which defaults suit the course. Keep official assessment restrictions in effect."),
    "enrollments.none_active": Rule("enrollments", "Review the course roster", "Confirm whether enrollment is expected and use Students to update the roster."),
    "strategy.objective_activity": Rule("strategy", "Plan an objective-aligned activity", "Consider a short formative exercise and use the objective to define a check for understanding.", "teaching_suggestion"),
}


@dataclass(frozen=True)
class Candidate:
    id: str
    rule_id: str
    title: str
    description: str
    priority: Priority
    fingerprint: str
    evidence: list[Evidence]
    href: str


@dataclass(frozen=True)
class CourseRecords:
    course: Course
    topics: list[CourseTopic]
    objectives: list[LearningObjective]
    material_count: int
    materials_by_topic: dict[str, list[LearningMaterial]]
    enrollments: dict[str, int]
    missions: list[LearningMission]
    missions_with_objectives: set[str]
    policies: CoursePolicies


def collect_records(db, course: Course) -> CourseRecords:
    topics = list(db.scalars(select(CourseTopic).where(CourseTopic.course_id == course.id, CourseTopic.archived_at.is_(None))
                             .order_by(CourseTopic.week, CourseTopic.id)))
    objectives = list(db.scalars(select(LearningObjective).where(
        LearningObjective.course_id == course.id, LearningObjective.archived_at.is_(None)
    ).order_by(LearningObjective.created_at, LearningObjective.id)))
    materials = list(db.scalars(select(LearningMaterial).where(
        LearningMaterial.course_id == course.id, LearningMaterial.lecturer_id == course.lecturer_id
    ).order_by(LearningMaterial.title, LearningMaterial.id)))
    by_topic = defaultdict(list)
    for material in materials:
        if material.topic_id is not None:
            by_topic[material.topic_id].append(material)
    enrollments = dict(db.execute(select(CourseEnrollment.status, func.count()).where(
        CourseEnrollment.course_id == course.id
    ).group_by(CourseEnrollment.status)).all())
    missions = list(db.scalars(select(LearningMission).where(
        LearningMission.course_id == course.id, LearningMission.status != "archived"
    ).order_by(LearningMission.id)))
    linked = set(db.scalars(select(MissionObjective.mission_id).join(
        LearningObjective, (LearningObjective.id == MissionObjective.objective_id)
        & (LearningObjective.course_id == MissionObjective.course_id)
    ).where(MissionObjective.course_id == course.id, LearningObjective.archived_at.is_(None))))
    return CourseRecords(course, topics, objectives, len(materials), dict(by_topic),
                         enrollments, missions, linked, list_policies(db, course))


def course_scope(course: Course, detail: str, href: str | None = None) -> Evidence:
    return Evidence(kind="course", id=f"course:{course.id}", title=f"{course.code} — {course.name}",
                    excerpt=detail, href=href or f"/lecturer/courses/{course.id}")


def evaluate(records: CourseRecords, now: datetime) -> list[Candidate]:
    course = records.course
    if course.status != "active":
        return []
    plan = f"/lecturer/courses/{course.id}?view=topics"
    objectives_path = f"/lecturer/courses/{course.id}?view=objectives"
    materials = f"/lecturer/materials?course_id={course.id}"
    roster = f"/lecturer/students?course_id={course.id}"
    policies = f"/lecturer/policies?course_id={course.id}"
    missions = f"/lecturer/missions?course_id={course.id}"
    items: list[Candidate] = []

    def add(rule_id: str, priority: Priority, detail: str, href: str,
            sources: list[Evidence] | None = None, *, subject: str = "", change: tuple = (), suffix: str = ""):
        fingerprint = sha256(dumps((rule_id, subject, change), separators=(",", ":")).encode()).hexdigest()
        identity = str(uuid5(NAMESPACE_URL, f"lecturer-agent:{course.id}:{fingerprint}"))
        title = RULES[rule_id].title + (f" — {suffix}" if suffix else "")
        items.append(Candidate(identity, rule_id, title, detail, priority, fingerprint,
                               sources or [course_scope(course, detail, href)], href))

    if not records.objectives:
        add("planning.no_objectives", "medium", "The course plan has no active learning objective records.", objectives_path)
    if not records.topics:
        add("planning.no_topics", "medium", "The course plan has no active weekly topic records.", plan)
    if not records.material_count:
        add("materials.none", "medium", "The course library has no uploaded material records.", materials)
    active = records.enrollments.get("active", 0)
    if not active:
        removed = records.enrollments.get("removed", 0)
        add("enrollments.none_active", "medium", f"The roster has 0 active enrollments and {removed} removed enrollment records.",
            roster, change=(removed,))
    if not any(row.configured_level is not None for row in records.policies.policies):
        add("policies.review_defaults", "low", "No course-specific AI policy overrides are recorded. Effective defaults still apply.", policies)

    by_topic = defaultdict(list)
    for mission in records.missions:
        by_topic[mission.topic_id].append(mission)
        href = f"/lecturer/missions/{mission.id}"
        if mission.status == "draft" and mission.due_at is not None and mission.due_at <= now + DRAFT_WINDOW:
            overdue = mission.due_at <= now
            date = mission.due_at.strftime("%Y-%m-%d %H:%M UTC")
            detail = f"The mission remains a draft. Its planned deadline {('passed at' if overdue else 'is')} {date}."
            context = detail + (f" Draft instructions: {mission.instructions[:350]}" if mission.instructions else "")
            source = Evidence(kind="mission", id=f"mission:{mission.id}", title=mission.title, excerpt=context, href=href)
            add("missions.draft_due", "high", detail, href, [source], subject=mission.id,
                change=(mission.due_at.isoformat(), overdue), suffix=mission.title)
        if mission.status == "published" and records.objectives and mission.id not in records.missions_with_objectives:
            detail = "The published mission has no link to an active course objective."
            source = Evidence(kind="mission", id=f"mission:{mission.id}", title=mission.title, excerpt=detail, href=href)
            add("missions.objective_gap", "medium", detail, href, [source], subject=mission.id, suffix=mission.title)

    for topic in records.topics:
        topic_materials = records.materials_by_topic.get(topic.id, [])
        source = Evidence(kind="topic", id=f"topic:{topic.id}", title=f"Week {topic.week} · {topic.title}", href=plan)
        if records.material_count and not topic_materials:
            detail = "No material record in the course library is linked to this weekly topic."
            add("materials.topic_gap", "low", detail, materials + f"&topic_id={topic.id}",
                [source.model_copy(update={"excerpt": detail})], subject=topic.id, change=(topic.week,), suffix=topic.title)
        if topic_materials and not by_topic[topic.id]:
            count = len(topic_materials)
            detail = f"This weekly topic has {count} linked material {'record' if count == 1 else 'records'} and no non-archived mission."
            material = topic_materials[0]
            reference = Evidence(kind="document", id=f"material:{material.id}", material_id=material.id,
                                 file_type=material.file_type, title=material.title,
                                 excerpt="This material is registered in the private course library.",
                                 href=f"/api/v1/materials/{material.id}/file")
            add("missions.topic_gap", "low", detail, missions,
                [source.model_copy(update={"excerpt": detail}), reference],
                subject=topic.id, change=(topic.week,), suffix=topic.title)

    if records.objectives and records.topics:
        objective = records.objectives[0]
        detail = "A recorded course objective can anchor a formative activity. No learner outcome was evaluated."
        source = Evidence(kind="objective", id=f"objective:{objective.id}", title="Course learning objective",
                          excerpt=objective.text[:500], href=objectives_path)
        add("strategy.objective_activity", "low", detail, source.href, [source], subject=objective.id,
            change=(objective.text,))
    return sorted(items, key=lambda item: (PRIORITY_ORDER[item.priority], RULES[item.rule_id].origin == "teaching_suggestion",
                                           item.rule_id, item.title.casefold(), item.id))
