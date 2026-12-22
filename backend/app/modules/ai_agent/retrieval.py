from dataclasses import dataclass
from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.ai_agent.contracts import StudentAgentContracts
from app.modules.ai_agent.provider import Evidence
from app.modules.lecturer.agent_models import MaterialTextIndex
from app.modules.lecturer.agent_retrieval import rank, terms
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.material_index import extract_text
from app.modules.lecturer.material_models import LearningMaterial
from app.modules.lecturer.material_storage import MaterialStorage


@dataclass(frozen=True)
class Retrieved:
    evidence: Evidence
    revision: str


def objectives(db: Session, course_id: str):
    return select(LearningObjective).where(
        LearningObjective.course_id == course_id, LearningObjective.archived_at.is_(None),
    )


def granted_materials(db: Session, enrollment: CourseEnrollment, contracts: StudentAgentContracts):
    if contracts.material_grants is None:
        return []
    ids = sorted(set(contracts.material_grants(db, enrollment)))[:500]
    if not ids:
        return []
    return db.scalars(select(LearningMaterial).where(
        LearningMaterial.course_id == enrollment.course_id, LearningMaterial.id.in_(ids),
    ).order_by(LearningMaterial.id).execution_options(populate_existing=True)).all()


def course_sources(db: Session, course: Course) -> list[tuple[str, str, str]]:
    sources = [(f"course:{course.id}", course.name, course.description)]
    for topic in db.scalars(select(CourseTopic).where(
        CourseTopic.course_id == course.id, CourseTopic.archived_at.is_(None),
    ).order_by(CourseTopic.id).limit(200).execution_options(populate_existing=True)):
        sources.append((f"topic:{topic.id}", topic.title, topic.content))
    for objective in db.scalars(objectives(db, course.id).order_by(LearningObjective.id).limit(200).execution_options(populate_existing=True)):
        sources.append((f"objective:{objective.id}", "Learning objective", objective.text))
    return sources


def text_revision(title: str, content: str) -> str:
    return sha256((title + "\0" + content).encode()).hexdigest()


# Conversational function words are weak evidence of a topical match, especially in handouts.
LOW_SIGNAL_TERMS = frozenset(
    "i me you your yours it its we us our they them their he she am be been do did doing "
    "will shall just very really something anything like more again another here there".split()
)


def topical_terms(text: str) -> set[str]:
    return terms(text) - LOW_SIGNAL_TERMS


def retrieve(db: Session, course: Course, enrollment: CourseEnrollment, contracts: StudentAgentContracts,
             storage: MaterialStorage, question: str) -> list[Retrieved]:
    words = topical_terms(question)
    if not words:
        return []
    candidates: list[tuple[int, Retrieved]] = []
    for source_id, title, content in course_sources(db, course):
        score = rank(words, title, content)
        if score and content.strip():
            candidates.append((score, Retrieved(Evidence(id=source_id, title=title, excerpt=content[:1000]),
                                                text_revision(title, content))))

    materials = sorted(granted_materials(db, enrollment, contracts),
                       key=lambda item: rank(words, item.title, item.description), reverse=True)
    uncached = 0
    for item in materials[:50]:
        cached = cached_passages(db, item)
        if cached is not None:
            passages = cached
        elif uncached < 2:
            uncached += 1
            _, passages = extract_text(storage, item)
        else:
            continue
        for position, passage in enumerate(passages):
            score = rank(words, item.title, passage["text"])
            if score and passage["text"].strip():
                source = Evidence(id=f"material:{item.id}:{position}", title=item.title,
                                  excerpt=passage["text"][:1000], location=str(passage["location"]))
                candidates.append((score, Retrieved(source, str(item.version))))
    return [candidate for _, candidate in sorted(candidates, key=lambda item: -item[0])[:8]]


def sources_current(db: Session, course: Course, enrollment: CourseEnrollment,
                    contracts: StudentAgentContracts, refs: list[dict]) -> bool:
    if not refs:
        return True
    revisions = {key: text_revision(title, content) for key, title, content in course_sources(db, course)}
    if any(ref["id"].startswith("material:") for ref in refs):
        revisions.update({f"material:{item.id}": str(item.version)
                          for item in granted_materials(db, enrollment, contracts)})
    return all(revisions.get(ref["id"].rsplit(":", 1)[0] if ref["id"].startswith("material:")
                             else ref["id"]) == ref["revision"] for ref in refs)


def cached_passages(db: Session, item: LearningMaterial) -> list[dict] | None:
    cached = db.get(MaterialTextIndex, item.id, populate_existing=True)
    if cached and cached.storage_key == item.storage_key:
        return cached.passages
    return None


def citation_evidence(db: Session, course: Course, enrollment: CourseEnrollment, contracts: StudentAgentContracts,
                      storage: MaterialStorage, ref: dict) -> Evidence | None:
    source_id = ref["id"]
    if source_id.startswith("material:"):
        _, material_id, position = source_id.split(":")
        material = next((item for item in granted_materials(db, enrollment, contracts) if item.id == material_id), None)
        if material is None or str(material.version) != ref["revision"]:
            return None
        passages = cached_passages(db, material)
        if passages is None:
            _, passages = extract_text(storage, material)
        offset = int(position)
        if offset >= len(passages):
            return None
        return Evidence(id=source_id, title=material.title, excerpt=passages[offset]["text"][:1000],
                        location=str(passages[offset]["location"]))

    for key, title, content in course_sources(db, course):
        if key == source_id and text_revision(title, content) == ref["revision"]:
            return Evidence(id=key, title=title, excerpt=content[:1000])
    return None
