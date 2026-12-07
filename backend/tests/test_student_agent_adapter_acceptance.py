from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.ai_agent.contracts import ActivityContext, StudentAgentContracts
from app.modules.ai_agent.insights import analytics_snapshot, lecturer_insights
from app.modules.ai_agent.learning import VerifiedAttempt, record_verified_attempt
from app.modules.ai_agent.models import Turn
from app.modules.lecturer.course_models import LearningObjective
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.material_models import LearningMaterial
from app.modules.lecturer.material_validation import MIME_TYPES
from app.modules.lecturer.policy_schemas import Activity
from test_courses import create_course, login, store, test_hash
from test_lecturer_agent import docx
from test_materials import upload
from test_student_agent import course_agent_path
from test_student_agent_integration import RecordingProvider


@dataclass(frozen=True)
class IssuedActivity:
    course_id: str
    enrollment_id: str
    context: ActivityContext
    eligible: bool = True


class PartnerServices:
    """Fictional owner decisions for exercising the shared app boundary."""

    def __init__(self):
        self.activities: dict[str, IssuedActivity] = {}
        self.grants: dict[str, set[str]] = {}
        self.material_calls: list[str] = []

    def resolve_activity(self, db: Session, enrollment: CourseEnrollment,
                         context_id: str | None) -> ActivityContext | None:
        record = self.activities.get(context_id) if context_id is not None else None
        if (record is None or not record.eligible or record.course_id != enrollment.course_id
                or record.enrollment_id != enrollment.id):
            return None
        return record.context

    def material_grants(self, db: Session, enrollment: CourseEnrollment) -> set[str]:
        self.material_calls.append(enrollment.id)
        return self.grants.get(enrollment.id, set()).copy()


@pytest.fixture
def integration(store, tmp_path, request):
    settings, engine = store
    settings = settings.model_copy(update={
        "ai_provider": "disabled", "student_agent_demo": False, "material_storage_dir": tmp_path / "materials",
    })
    partners = PartnerServices()
    provider = RecordingProvider()
    scenario = getattr(request, "param", "configured")
    contracts = None
    if scenario != "unconfigured":
        contracts = StudentAgentContracts(
            resolve_activity=partners.resolve_activity,
            material_grants=partners.material_grants if scenario == "configured" else None,
        )
    app = create_app(settings, student_provider=provider, student_contracts=contracts)
    with TestClient(app) as lecturer, TestClient(app) as student:
        lecturer_headers = login(lecturer)
        student_headers = login(student, "student@example.test")
        lecturer_id = lecturer.get("/api/v1/auth/session").json()["user"]["id"]
        student_id = student.get("/api/v1/auth/session").json()["user"]["id"]
        course = create_course(lecturer, lecturer_headers, description="Kestrel routing matches destination prefixes.")
        response = lecturer.post("/api/v1/enrollments", headers=lecturer_headers,
                                 json={"course_id": course["id"], "student_id": student_id})
        assert response.status_code == 201, response.text
        enrollment_id = response.json()["id"]
        context_id = str(uuid4())
        partners.activities[context_id] = IssuedActivity(
            course["id"], enrollment_id, ActivityContext(Activity.LECTURE_REVISION, "r1"),
        )
        path = course_agent_path(course["id"])
        assert student.put(path, headers=student_headers).status_code == 200
        yield AcceptanceCase(lecturer, lecturer_headers, lecturer_id, student, student_headers, student_id,
                             course, enrollment_id, context_id, path, partners, provider, engine)


@dataclass
class AcceptanceCase:
    lecturer: TestClient
    lecturer_headers: dict
    lecturer_id: str
    student: TestClient
    student_headers: dict
    student_id: str
    course: dict
    enrollment_id: str
    context_id: str
    path: str
    partners: PartnerServices
    provider: RecordingProvider
    engine: Engine

    def open_thread(self) -> str:
        response = self.student.post(self.path + "/conversations", headers=self.student_headers,
                                     json={"context_id": self.context_id})
        assert response.status_code == 201, response.text
        return self.path + "/conversations/" + response.json()["id"]

    def send(self, thread: str, message="Explain kestrel routing."):
        return self.student.post(thread + "/messages", headers=self.student_headers,
                                 json={"request_id": str(uuid4()), "message": message})

    def upload(self, course: dict, excerpt: str) -> str:
        response = upload(self.lecturer, self.lecturer_headers, course, title="Kestrel worksheet",
                          file=("kestrel.docx", docx(excerpt), MIME_TYPES["docx"]))
        assert response.status_code == 201, response.text
        return response.json()["id"]


@pytest.mark.parametrize("invalid", ["missing", "unknown", "cross-course", "cross-enrollment", "ineligible"])
def test_invalid_activity_context_denies_before_retrieval(integration, invalid, test_hash):
    case = integration
    context_id = case.context_id
    record = case.partners.activities[context_id]
    if invalid == "missing":
        context_id = None
    elif invalid == "unknown":
        context_id = str(uuid4())
    elif invalid == "cross-course":
        other = create_course(case.lecturer, case.lecturer_headers, code="NET311")
        response = case.lecturer.post("/api/v1/enrollments", headers=case.lecturer_headers,
                                      json={"course_id": other["id"], "student_id": case.student_id})
        assert response.status_code == 201, response.text
        case.partners.activities[context_id] = replace(record, course_id=other["id"],
                                                       enrollment_id=response.json()["id"])
    elif invalid == "cross-enrollment":
        with Session(case.engine) as db:
            peer = User(email="adapter-peer@example.test", display_name="Fictional peer",
                        role="student", password_hash=test_hash)
            db.add(peer)
            db.flush()
            peer_id = peer.id
            db.commit()
        response = case.lecturer.post("/api/v1/enrollments", headers=case.lecturer_headers,
                                      json={"course_id": case.course["id"], "student_id": peer_id})
        assert response.status_code == 201, response.text
        case.partners.activities[context_id] = replace(record, enrollment_id=response.json()["id"])
    else:
        case.partners.activities[context_id] = replace(record, eligible=False)

    for suffix in ("/conversations", "/plans"):
        response = case.student.post(case.path + suffix, headers=case.student_headers,
                                     json={"context_id": context_id})
        assert response.status_code == 403
    assert not case.partners.material_calls
    assert not case.provider.prompts


@pytest.mark.parametrize("integration", ["unconfigured"], indirect=True)
def test_unconfigured_app_fails_closed_even_with_provider(integration):
    case = integration
    response = case.student.post(case.path + "/conversations", headers=case.student_headers,
                                 json={"context_id": case.context_id})
    assert response.status_code == 403
    assert not case.provider.prompts


@pytest.mark.parametrize("activity", [Activity.OFFICIAL_QUIZZES, Activity.MIDTERM_EXAMINATIONS, Activity.FINAL_EXAMINATIONS])
def test_protected_activity_never_invokes_provider(integration, activity):
    case = integration
    thread = case.open_thread()
    record = case.partners.activities[case.context_id]
    case.partners.activities[case.context_id] = replace(record, context=ActivityContext(activity, "r2"))
    assert case.send(thread).status_code == 403
    assert case.student.get(thread).status_code == 403
    for suffix in ("/conversations", "/plans"):
        response = case.student.post(case.path + suffix, headers=case.student_headers,
                                     json={"context_id": case.context_id})
        assert response.status_code == 403
    assert not case.partners.material_calls
    assert not case.provider.prompts


@pytest.mark.parametrize(("change", "status"), [("revision", 409), ("eligibility", 403)])
def test_inflight_activity_change_discards_reply(integration, change, status):
    case = integration
    thread = case.open_thread()
    record = case.partners.activities[case.context_id]

    def change_activity():
        updated = (replace(record, context=replace(record.context, revision="r2")) if change == "revision"
                   else replace(record, eligible=False))
        case.partners.activities[case.context_id] = updated

    case.provider.before_reply = change_activity
    assert case.send(thread).status_code == status
    assert len(case.provider.prompts) == 1
    with Session(case.engine) as db:
        assert db.scalars(select(Turn)).all() == []


def test_activity_revision_hides_previous_reply(integration):
    case = integration
    thread = case.open_thread()
    sent = case.send(thread)
    assert sent.status_code == 200
    assert sent.json()["reply"] is not None
    record = case.partners.activities[case.context_id]
    case.partners.activities[case.context_id] = replace(record, context=replace(record.context, revision="r2"))
    history = case.student.get(thread).json()["items"]
    assert history[0]["reply"] is None
    assert history[0]["citations"] == []


@pytest.mark.parametrize("integration", ["no-material-adapter"], indirect=True)
def test_unconfigured_material_adapter_excludes_private_uploads(integration):
    case = integration
    case.upload(case.course, "Kestrels choose the longest matching prefix.")
    result = case.send(case.open_thread(), "What do kestrels choose?")
    assert result.status_code == 200
    assert result.json()["reply"]["insufficient_evidence"]
    assert result.json()["citations"] == []
    assert result.json()["knowledge_basis"] == "general_knowledge"
    assert not case.provider.prompts[-1].sources


def citation_path(thread, answer, material_id):
    source = next(item["id"] for item in answer["citations"] if item["id"].startswith(f"material:{material_id}:"))
    return f'{thread}/turns/{answer["id"]}/citations/{source}'


@pytest.mark.parametrize("change", ["revoke", "replace"])
def test_material_grants_filter_and_invalidate_citations(integration, change):
    case = integration
    thread = case.open_thread()
    original = "Kestrels choose the longest matching prefix."
    replacement = "Kestrels compare all eligible routes before forwarding."
    allowed = case.upload(case.course, original)
    private = case.upload(case.course, "Kestrels private same-course notes.")
    other = create_course(case.lecturer, case.lecturer_headers, code="NET311")
    foreign = case.upload(other, "Kestrels private cross-course notes.")
    query = "What do kestrels choose?"
    without_grants = case.send(thread, query)
    assert without_grants.status_code == 200
    assert without_grants.json()["reply"]["insufficient_evidence"]
    assert not case.provider.prompts[-1].sources

    case.partners.grants[case.enrollment_id] = {allowed, foreign}
    response = case.send(thread, query)
    assert response.status_code == 200, response.text
    answer = response.json()
    source_ids = [item.id.split(":")[1] for item in case.provider.prompts[-1].sources if item.id.startswith("material:")]
    assert source_ids == [allowed]
    assert private not in source_ids and foreign not in source_ids
    citation = citation_path(thread, answer, allowed)
    assert case.student.get(citation).json()["excerpt"] == original

    if change == "revoke":
        case.partners.grants[case.enrollment_id].remove(allowed)
    else:
        with Session(case.engine) as db:
            old_version = db.get(LearningMaterial, allowed).version
        response = case.lecturer.put(f"/api/v1/materials/{allowed}", headers=case.lecturer_headers,
                                    data={"title": "Kestrel worksheet", "course_id": case.course["id"]},
                                    files={"file": ("kestrel.docx", docx(replacement), MIME_TYPES["docx"])})
        assert response.status_code == 200, response.text
        with Session(case.engine) as db:
            assert db.get(LearningMaterial, allowed).version > old_version

    assert case.student.get(citation).status_code == 404
    history = case.student.get(thread)
    assert history.status_code == 200
    turn = next(item for item in history.json()["items"] if item["id"] == answer["id"])
    assert turn["reply"] is None
    assert turn["citations"] == []

    response = case.send(thread, query)
    assert response.status_code == 200
    if change == "revoke":
        assert response.json()["reply"]["insufficient_evidence"]
        assert len(case.provider.prompts) == 3
        assert not case.provider.prompts[-1].sources
    else:
        citation = citation_path(thread, response.json(), allowed)
        assert case.student.get(citation).json()["excerpt"] == replacement


def test_conflicting_attempt_retry_and_independent_consent_withdrawal(integration):
    case = integration
    with Session(case.engine) as db:
        objective = LearningObjective(course_id=case.course["id"], text="Explain routing prefixes.")
        db.add(objective)
        db.flush()
        objective_id = objective.id
        db.commit()

    def record(attempt):
        with Session(case.engine) as db:
            result = record_verified_attempt(db, case.student_id, case.course["id"], "student_learning", attempt)
            db.commit()
            return result

    attempt = VerifiedAttempt(attempt_id=uuid4(), objective_id=objective_id, outcome="incorrect",
                              misconception_code="prefix_confusion", provenance="demo",
                              observed_at=datetime.now(UTC) - timedelta(minutes=1))
    first_id = record(attempt)
    assert record(attempt) == first_id
    conflict = attempt.model_copy(update={"outcome": "correct", "misconception_code": None})
    with pytest.raises(HTTPException) as exc:
        record(conflict)
    assert exc.value.status_code == 409
    assert record(attempt.model_copy(update={"attempt_id": uuid4()})) != first_id

    def set_sharing(lecturer: bool, analytics: bool):
        response = case.student.put(case.path + "/preferences", headers=case.student_headers,
                                    json={"collect_memory": True, "share_lecturer": lecturer,
                                          "share_analytics": analytics})
        assert response.status_code == 200

    def projections():
        with Session(case.engine) as db:
            return (lecturer_insights(db, case.lecturer_id, case.course["id"]),
                    analytics_snapshot(db, case.lecturer_id, case.course["id"]))

    set_sharing(True, True)
    lecturer_view, events = projections()
    assert len(lecturer_view) == 1 and len(events) == 2
    set_sharing(False, True)
    assert projections() == ([], events)
    set_sharing(True, False)
    assert projections() == (lecturer_view, [])
    observations = case.student.get(case.path + "/memory").json()["observations"]
    assert len(observations) == 2
    assert next(row for row in observations if row["id"] == first_id)["outcome"] == "incorrect"
