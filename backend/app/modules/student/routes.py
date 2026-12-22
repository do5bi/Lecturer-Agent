from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.core.database import DbSession
from app.core.identity import utc_now
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective
from app.modules.lecturer.material_models import LearningMaterial
from app.modules.lecturer.material_routes import stream_material
from app.modules.lecturer.policy_schemas import Activity
from app.modules.lecturer.policy_service import get_effective_policy
from app.modules.student.access import Student, StudentWrite, course_access, enrollments, visible_materials
from app.modules.student.models import Assignment, PracticeAttempt
from app.modules.student.check_questions import grade_check
from app.modules.student.practice import catalog, items_for, record_evidence
from app.modules.student.schemas import (
    AnswerSheet, Attempt, CheckAnswer, CheckResult, CourseDetail, CourseSummary, Dashboard, Mission, MissionDetail,
    QuestionFeedback, Quiz, Resource, Submission,
)


router = APIRouter(prefix="/student", tags=["Student learning"], responses={
    401: {"description": "Student session required"},
    403: {"description": "Student role or valid CSRF token required"},
    404: {"description": "Record unavailable for this enrollment"},
})


def mission_view(item: Assignment, course_id: str) -> Mission:
    return Mission(
        **item.snapshot, id=item.id, course_id=course_id, state=item.state, published_at=item.published_at, due_at=item.due_at,
        started_at=item.started_at, completed_at=item.completed_at, cancelled_at=item.cancelled_at,
    )


def assignment_for(db: DbSession, enrollment_id: str, assignment_id: UUID) -> Assignment:
    item = db.scalar(select(Assignment).where(Assignment.id == str(assignment_id), Assignment.enrollment_id == enrollment_id))
    if item is None:
        raise HTTPException(404, "Mission assignment not found.")
    return item


def resources_for(course_id: str):
    return visible_materials().where(LearningMaterial.course_id == course_id)


def mission_detail(db: DbSession, item: Assignment, course_id: str) -> MissionDetail:
    mission = mission_view(item, course_id)
    resources = []
    if mission.topic_id and item.state != "cancelled":
        resources = list(db.scalars(resources_for(course_id).where(LearningMaterial.topic_id == mission.topic_id)
                                    .order_by(LearningMaterial.title)))
    return MissionDetail(**mission.model_dump(), materials=[Resource.model_validate(resource) for resource in resources],
                         submission=item.submission)


@router.get("/dashboard", response_model=Dashboard)
def dashboard(db: DbSession, student: Student):
    rows = db.execute(enrollments(student.user.id).order_by(Course.code, Course.id)).all()
    scopes = {enrollment.id: course.id for course, enrollment in rows}
    assignment_scope = Assignment.enrollment_id.in_(scopes)
    counts = dict(db.execute(select(Assignment.state, func.count()).where(assignment_scope)
                             .group_by(Assignment.state)).all())
    assignments = db.scalars(select(Assignment).where(assignment_scope)
                            .order_by(func.coalesce(Assignment.cancelled_at, Assignment.completed_at, Assignment.published_at).desc(),
                                      Assignment.id).limit(6)).all()
    upcoming = db.scalars(
        select(Assignment).where(assignment_scope, Assignment.state.in_(("assigned", "in_progress")), Assignment.due_at > utc_now())
        .order_by(Assignment.due_at, Assignment.id).limit(6)
    ).all()
    materials = db.scalars(visible_materials().where(LearningMaterial.course_id.in_(scopes.values()))
                           .order_by(LearningMaterial.uploaded_at.desc(), LearningMaterial.id).limit(6)).all()
    attempts = db.scalar(select(func.count()).select_from(PracticeAttempt).where(PracticeAttempt.enrollment_id.in_(scopes)))
    return Dashboard(
        courses=[CourseSummary.model_validate(course) for course, _ in rows],
        missions=[mission_view(item, scopes[item.enrollment_id]) for item in assignments],
        upcoming_missions=[mission_view(item, scopes[item.enrollment_id]) for item in upcoming],
        recent_materials=[(item.course_id, Resource.model_validate(item)) for item in materials],
        pending=counts.get("assigned", 0) + counts.get("in_progress", 0),
        completed=counts.get("completed", 0), practice_attempts=attempts or 0,
    )


@router.get("/courses", response_model=list[CourseSummary])
def courses(db: DbSession, student: Student):
    return db.scalars(enrollments(student.user.id).order_by(Course.code, Course.id)).all()


@router.get("/courses/{course_id}", response_model=CourseDetail)
def course_detail(course_id: UUID, db: DbSession, student: Student):
    course, _ = course_access(db, course_id, student)
    topics = db.scalars(select(CourseTopic).where(CourseTopic.course_id == course.id, CourseTopic.archived_at.is_(None))
                        .order_by(CourseTopic.week, CourseTopic.id))
    objectives = db.scalars(select(LearningObjective.text).where(
        LearningObjective.course_id == course.id, LearningObjective.archived_at.is_(None),
    ).order_by(LearningObjective.created_at, LearningObjective.id))
    materials = db.scalars(resources_for(course.id).order_by(LearningMaterial.uploaded_at.desc(), LearningMaterial.id))
    policy = get_effective_policy(db, course, Activity.LECTURE_REVISION)
    return CourseDetail(**CourseSummary.model_validate(course).model_dump(), revision_assistance=policy.effective.level,
                        topics=list(topics), objectives=list(objectives), materials=list(materials))


@router.get("/courses/{course_id}/materials/{material_id}/file", response_class=StreamingResponse)
def material_file(course_id: UUID, material_id: UUID, db: DbSession, request: Request, student: Student, preview: bool = False):
    course, _ = course_access(db, course_id, student)
    material = db.scalar(resources_for(course.id).where(LearningMaterial.id == str(material_id)))
    if material is None:
        raise HTTPException(404, "Learning material not found.")
    return stream_material(request, material, preview)


@router.get("/courses/{course_id}/missions", response_model=list[Mission])
def missions(course_id: UUID, db: DbSession, student: Student):
    course, enrollment = course_access(db, course_id, student)
    items = db.scalars(select(Assignment).where(Assignment.enrollment_id == enrollment.id)
                       .order_by(Assignment.published_at.desc(), Assignment.id))
    return [mission_view(item, course.id) for item in items]


@router.get("/courses/{course_id}/missions/{assignment_id}", response_model=MissionDetail)
def read_mission(course_id: UUID, assignment_id: UUID, db: DbSession, student: Student):
    course, enrollment = course_access(db, course_id, student)
    return mission_detail(db, assignment_for(db, enrollment.id, assignment_id), course.id)


@router.post("/courses/{course_id}/missions/{assignment_id}/start", response_model=MissionDetail)
def start_mission(course_id: UUID, assignment_id: UUID, db: DbSession, student: StudentWrite):
    course, enrollment = course_access(db, course_id, student, write=True)
    item = assignment_for(db, enrollment.id, assignment_id)
    if item.state == "cancelled":
        raise HTTPException(409, "The lecturer cancelled this mission.")
    if item.state == "assigned":
        if item.due_at <= utc_now():
            raise HTTPException(409, "The mission deadline has passed.")
        item.state, item.started_at = "in_progress", utc_now()
    result = mission_detail(db, item, course.id)
    db.commit()
    return result


@router.post("/courses/{course_id}/missions/{assignment_id}/submit", response_model=MissionDetail)
def submit_mission(course_id: UUID, assignment_id: UUID, body: Submission, db: DbSession, student: StudentWrite):
    course, enrollment = course_access(db, course_id, student, write=True)
    item = assignment_for(db, enrollment.id, assignment_id)
    if item.state == "completed" and item.submission == body.response:
        return mission_detail(db, item, course.id)
    if item.state != "in_progress":
        raise HTTPException(409, "Only an in-progress mission can be submitted.")
    if item.due_at <= utc_now():
        raise HTTPException(409, "The mission deadline has passed.")
    item.state, item.completed_at, item.submission = "completed", utc_now(), body.response
    result = mission_detail(db, item, course.id)
    db.commit()
    return result


@router.get("/courses/{course_id}/practice", response_model=list[Quiz])
def quizzes(course_id: UUID, db: DbSession, student: Student):
    course, _ = course_access(db, course_id, student)
    return catalog(course.id)


@router.get("/courses/{course_id}/practice/attempts", response_model=list[Attempt])
def practice_attempts(course_id: UUID, db: DbSession, student: Student):
    _, enrollment = course_access(db, course_id, student)
    return db.scalars(select(PracticeAttempt).where(PracticeAttempt.enrollment_id == enrollment.id)
                      .order_by(PracticeAttempt.submitted_at.desc(), PracticeAttempt.id).limit(50)).all()


@router.post("/courses/{course_id}/practice/checks", response_model=CheckResult)
def answer_check(course_id: UUID, body: CheckAnswer, db: DbSession, student: StudentWrite):
    """Grade one check question offered in the agent chat. Only this graded answer becomes evidence."""
    course, _ = course_access(db, course_id, student, write=True)
    if not catalog(course.id):
        raise HTTPException(404, "Practice is not available for this course.")
    item, recorded = grade_check(db, student.user.id, course.id, str(body.attempt_id), body.question_id,
                                 body.selected, utc_now())
    db.commit()
    return CheckResult(question_id=body.question_id, selected=body.selected, correct=item.correct,
                       is_correct=body.selected == item.correct, explanation=item.explanation, recorded=recorded)


@router.post("/courses/{course_id}/practice/{quiz_id}/attempts", response_model=Attempt)
def submit_attempt(course_id: UUID, quiz_id: UUID, body: AnswerSheet, db: DbSession, student: StudentWrite):
    course, enrollment = course_access(db, course_id, student, write=True)
    items = items_for(str(quiz_id))
    if items is None or not catalog(course.id):
        raise HTTPException(404, "Practice quiz not found.")
    previous = db.get(PracticeAttempt, (str(body.attempt_id), enrollment.id))
    if previous:
        if previous.quiz_id == str(quiz_id) and previous.answers == body.answers:
            return previous
        raise HTTPException(409, "Use a new attempt ID.")
    if body.answers.keys() != {item.question.id for item in items} or any(
        not 0 <= body.answers[item.question.id] < len(item.question.options) for item in items
    ):
        raise HTTPException(422, "Choose one valid option for each question.")
    feedback = [QuestionFeedback(question=item.question, selected=body.answers[item.question.id], correct=item.correct,
                                 explanation=item.explanation) for item in items]
    attempt = PracticeAttempt(id=str(body.attempt_id), enrollment_id=enrollment.id, quiz_id=str(quiz_id), answers=body.answers,
                              score=sum(row.selected == row.correct for row in feedback), total=len(feedback),
                              feedback=[row.model_dump(mode="json") for row in feedback], submitted_at=utc_now())
    db.add(attempt)
    record_evidence(db, student.user.id, course.id, attempt.id, attempt.submitted_at, body.answers, str(quiz_id), items)
    db.commit()
    return attempt
