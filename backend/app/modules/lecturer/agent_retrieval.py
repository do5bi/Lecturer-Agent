import re
from urllib.parse import urlencode

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.identity import User, utc_now
from app.modules.lecturer.agent_models import MaterialTextIndex
from app.modules.lecturer.agent_schemas import Evidence
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.material_index import extract_text, write_current_index
from app.modules.lecturer.material_models import LearningMaterial
from app.modules.lecturer.material_storage import MaterialStorage
from app.modules.lecturer.mission_models import LearningMission
from app.modules.lecturer.mission_routes import mission_objectives
from app.modules.lecturer.policy_service import list_policies


STOP = set("what which when where how could would should please about tell show explain from that this these those my the are can for and does with have of in is to on a".split())
GROUPS = {
    "topic": {"topic", "topics", "weekly", "week", "weeks", "plan", "syllabus"},
    "objective": {"objective", "objectives", "outcome", "outcomes", "goals"},
    "roster": {"enrolled", "enrollment", "enrollments", "students", "student", "learners", "learner", "roster", "class"},
    "mission": {"mission", "missions", "due", "deadline", "deadlines", "draft", "drafts", "published", "archived"},
    "policy": {"policy", "policies", "assistance", "allowed", "restriction", "quiz", "quizzes", "exam", "exams", "midterm", "final", "hints", "assessment"},
}
MISSING_STUDENT = {"grades", "grade", "progress", "mastery", "scores", "score", "trends", "submissions", "submission", "performance", "struggling", "difficulty"}
DOCUMENT_LIMIT = 3
STATUS_MESSAGES = {
    "pending": "More materials are awaiting indexing. Search again to index another batch.",
    "legacy": "Text extraction is unavailable for legacy DOC and PPT files. Their original downloads remain available in the library.",
    "no_text": "Some selected materials contain no extractable text. Scanned pages require OCR.",
    "partial": "Some documents were only partially indexed because they exceeded the extraction limits.",
    "unavailable": "Text could not be read from some selected documents.",
    "too_large": "Some selected materials exceed the 16 MiB text extraction limit.",
}


ARABIC_ALIASES = {
    "اسبوع": "week", "اسبوعية": "weekly", "اسابيع": "weeks", "موضوع": "topic", "موضوعات": "topics", "مواضيع": "topics",
    "اهداف": "objectives", "هدف": "objective", "تعلم": "learning", "مهمة": "mission", "مهام": "missions",
    "موعد": "deadline", "مواعيد": "deadlines", "قادمة": "upcoming", "متاخرة": "overdue", "مسودات": "drafts",
    "ارشيف": "archived", "منشورة": "published", "سياسة": "policy", "سياسات": "policies", "مساعدة": "assistance",
    "اختبار": "exam", "اختبارات": "exams", "طلاب": "students", "طالب": "student", "درجات": "grades",
    "تقدم": "progress", "توجيه": "routing", "شبكات": "networks", "شبكة": "network", "سادس": "6", "سادسة": "6",
    "تسجيل": "enrollment", "فصل": "class", "نهائي": "final", "نصفي": "midterm",
}
ARABIC_NORMALIZATION = str.maketrans("أإآى٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "اااي01234567890123456789")


def terms(text: str) -> set[str]:
    normalized = re.sub(r"[\u0640\u064b-\u065f]", "", text.casefold().translate(ARABIC_NORMALIZATION))
    words = set(re.findall(r"[^\W_]+", normalized)) - STOP
    aliases = {ARABIC_ALIASES.get(word, ARABIC_ALIASES.get(word.removeprefix("ال"))) for word in words}
    return words | (aliases - {None})


def rank(words: set[str], title: str, text: str = "") -> int:
    return 4 * len(words & terms(title)) + len(words & terms(text))


def get_documents(db: Session, course: Course, storage: MaterialStorage, words: set[str]):
    rows = db.execute(
        select(LearningMaterial, MaterialTextIndex).outerjoin(MaterialTextIndex,
            (LearningMaterial.id == MaterialTextIndex.material_id) & (LearningMaterial.storage_key == MaterialTextIndex.storage_key))
        .where(LearningMaterial.course_id == course.id, LearningMaterial.lecturer_id == course.lecturer_id)
        .order_by(LearningMaterial.uploaded_at.desc(), LearningMaterial.id).limit(101)
    ).all()
    metadata_limited = len(rows) > 100
    rows = sorted(rows[:100], key=lambda row: rank(words, row[0].title, row[0].description), reverse=True)
    evidence = []
    statuses = set()
    indexed = 0
    pending_writes = []
    for material, cached in rows:
        if cached is not None:
            status, passages = cached.status, cached.passages
        elif indexed < DOCUMENT_LIMIT:
            status, passages = extract_text(storage, material)
            if status != "unavailable":
                pending_writes.append((material, status, passages))
            indexed += 1
        else:
            status, passages = "pending", []
        statuses.add(status)
        for position, passage in enumerate(passages):
            score = rank(words, "", passage["text"])
            if score:
                item = Evidence(
                    id=f"material:{material.id}:{position}", kind="document", title=material.title,
                    excerpt=passage["text"], location=passage["location"], material_id=material.id,
                    file_type=material.file_type, href=f"/api/v1/materials/{material.id}/file",
                )
                evidence.append((score, item, material.storage_key))
    for material, status, passages in sorted(pending_writes, key=lambda work: work[0].id):
        write_current_index(db, material, status, passages)
    chosen = sorted(evidence, key=lambda candidate: candidate[0], reverse=True)[:5]
    limits = [msg for status, msg in STATUS_MESSAGES.items() if status in statuses]
    if metadata_limited:
        limits.append("Material search is limited to the 100 most recent sources in this course.")
    if not chosen:
        limits.append("No matching passage was found in the material text searched.")
    return [(item, key) for _, item, key in chosen], limits


def course_evidence(db: Session, course: Course, question: str, previous_question: str):
    words = terms(question)
    follow_up = re.search(r"\b(?:that|those|same)\s+(?:topic|week|mission|policy|objective)s?\b", question, re.I)
    short_follow_up = len(words) <= 4 and re.search(r"\b(?:those|that|it|them|more|also)\b", question, re.I)
    if follow_up or short_follow_up:
        words |= terms(previous_question)
    categories = {kind for kind, vocabulary in GROUPS.items() if words & vocabulary}
    past_due = bool(words & {"overdue", "pastdue"} or re.search(r"\bpast[\s-]+due\b", question, re.I)
                    or ("late" in words and "mission" in categories))
    deadlines = past_due or bool(words & {"due", "deadline", "deadlines"}
                                 or (words & {"upcoming", "next", "soon"} and "mission" in categories))
    deadline_evidence = []
    candidates: list[tuple[int, Evidence]] = []
    limits = []
    course_page = f"/lecturer/courses/{course.id}"

    def offer(kind, identity, title, excerpt, href, priority=0):
        points = rank(words, title, excerpt) + priority
        if points:
            candidates.append((points, Evidence(id=f"{kind}:{identity}", kind=kind, title=title,
                                               excerpt=excerpt[:1800], href=href)))

    offer("course", course.id, f"{course.code} · {course.name}", course.description or "No course description is available.",
          course_page, 1)
    for topic in db.scalars(select(CourseTopic).where(CourseTopic.course_id == course.id, CourseTopic.archived_at.is_(None))
                            .order_by(CourseTopic.week, CourseTopic.id).limit(200)):
        offer("topic", topic.id, f"Week {topic.week} · {topic.title}", topic.content, course_page + "?view=topics",
              8 if "topic" in categories else 0)
    for objective in db.scalars(select(LearningObjective).where(LearningObjective.course_id == course.id, LearningObjective.archived_at.is_(None))
                                .order_by(LearningObjective.created_at, LearningObjective.id).limit(200)):
        offer("objective", objective.id, "Learning objective", objective.text, course_page + "?view=objectives",
              8 if "objective" in categories else 0)
    mission_query = select(LearningMission).where(LearningMission.course_id == course.id)
    if words & {"draft", "drafts"}:
        mission_query = mission_query.where(LearningMission.status == "draft")
    elif "archived" in words:
        mission_query = mission_query.where(LearningMission.status == "archived")
    else:
        mission_query = mission_query.where(LearningMission.status == "published")
    if deadlines:
        now = utc_now()
        window = LearningMission.due_at < now if past_due else LearningMission.due_at >= now
        missions = db.scalars(mission_query.where(window).order_by(LearningMission.due_at, LearningMission.id).limit(8)).all()
        if not missions:
            timing = "overdue" if past_due else "upcoming"
            limits.append(f"No {timing} missions match the requested status in this course.")
    else:
        missions = db.scalars(mission_query.order_by(LearningMission.updated_at.desc(), LearningMission.id).limit(100)).all()
        missions = sorted(missions, key=lambda m: rank(words, m.title, m.instructions), reverse=True)[:8]
        if "mission" in categories and not missions:
            limits.append("No missions matching the requested status are available for this course.")

    for item in missions:
        if not deadlines and "mission" not in categories and not rank(words, item.title, item.instructions):
            continue
        objectives = " ".join(o.text for o in mission_objectives(db, item))
        topic = db.get(CourseTopic, item.topic_id) if item.topic_id else None
        info = [item.status.title(), f"Due {item.due_at:%Y-%m-%d %H:%M} UTC" if item.due_at else "No due date",
                f"Week {topic.week}: {topic.title}" if topic else "", item.instructions, objectives]
        excerpt = "\n".join(value for value in info if value)
        href = f"/lecturer/missions/{item.id}"
        if deadlines:
            deadline_evidence.append(Evidence(id=f"mission:{item.id}", kind="mission", title=item.title, excerpt=excerpt[:1800], href=href))
        else:
            offer("mission", item.id, item.title, excerpt, href, 8 if "mission" in categories else 0)
    if "policy" in categories:
        policies = list_policies(db, course).policies
        policy_terms = words - {"policy", "policies", "assistance", "ai", "allowed", "restriction", "hints"}
        exact = [item for item in policies if set(item.activity.value.split("_")) <= policy_terms]
        matched = exact or [item for item in policies if policy_terms & set(item.activity.value.split("_"))]
        if not matched and words & {"exam", "exams", "assessment", "midterm", "final"}:
            matched = [item for item in policies if item.protected_assessment]
        for policy in matched or policies:
            level = policy.effective.level.value.replace("_", " ").title()
            text = (f"Student assistance: {level}. Basis: {policy.effective.reason.replace('_', ' ')}."
                    + (f" {policy.explanation}" if policy.explanation else "")
                    + (f" Instructions: {policy.instructions}" if policy.instructions else ""))
            query = urlencode({"course_id": course.id, "activity": policy.activity.value})
            offer("policy", policy.activity.value, policy.activity.value.replace("_", " ").title(), text,
                  f"/lecturer/policies?{query}", 15)
        limits.append("Course policies describe student-facing assistance. The lecturer can ask about protected assessments.")
    if words & MISSING_STUDENT:
        limits.append("Student grades, scores, submissions, and individual learning progress or trends are unavailable.")
    if "roster" in categories or words & MISSING_STUDENT:
        count = db.scalar(select(func.count()).select_from(CourseEnrollment).where(
            CourseEnrollment.course_id == course.id, CourseEnrollment.status == "active"))
        offer("roster", course.id, "Course enrollment", f"{count} active enrollments.",
              "/lecturer/students?" + urlencode({"course_id": course.id}), 10)
        names = sorted(words - set().union(*GROUPS.values()) - MISSING_STUDENT)
        if names:
            for enrollment, user in db.execute(select(CourseEnrollment, User).join(User, User.id == CourseEnrollment.student_id)
                    .where(CourseEnrollment.course_id == course.id, CourseEnrollment.status == "active",
                           or_(*(User.display_name.icontains(word, autoescape=True) for word in names[:20])))
                    .order_by(User.display_name, CourseEnrollment.id).limit(10)):
                offer("student", enrollment.id, user.display_name, "Active enrollment in this course.",
                      f"/lecturer/students/{enrollment.id}", 8)
    # Relevance fills remaining slots without changing the ordered deadline results.
    ordered = deadline_evidence + [item for _, item in sorted(candidates, key=lambda entry: entry[0], reverse=True)[:8 - len(deadline_evidence)]]
    if all(item.kind == "course" for item in ordered):
        limits.append("No matching course record beyond the course summary was found.")
    return ordered, limits, words
