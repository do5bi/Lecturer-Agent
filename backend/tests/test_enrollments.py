import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.lecturer.enrollment_models import CourseEnrollment, EnrollmentEvent
from app.seed_development import DEMO_COURSE_ID, DEMO_STUDENTS, seed
from test_courses import create_course, login, store, test_hash


URL = "/api/v1/enrollments"


@pytest.fixture
def roster(store):
    settings, engine = store
    with TestClient(create_app(settings)) as client:
        csrf = login(client)
        course = create_course(client, csrf)
        with Session(engine) as db:
            learner = db.scalar(select(User).where(User.email == "student@example.test"))
            lecturer = db.scalar(select(User).where(User.email == "first@example.test"))
            student_id, lecturer_id = learner.id, lecturer.id
        yield client, csrf, course, student_id, lecturer_id, engine


def enroll(client, csrf, course_id, student_id):
    return client.post(URL, headers=csrf, json={"course_id": course_id, "student_id": student_id})


def test_enrollment_lookup_create_and_duplicates(roster):
    client, csrf, course, student_id, lecturer_id, _ = roster
    lookup = {"course_id": course["id"], "email": " STUDENT@EXAMPLE.TEST "}
    candidate = client.post(URL + "/lookup", headers=csrf, json=lookup)
    assert candidate.status_code == 200
    assert candidate.json()["student"]["id"] == student_id and candidate.json()["enrollment_id"] is None
    assert client.post(URL + "/lookup", headers=csrf, json=lookup | {"email": "first@example.test"}).status_code == 404
    assert enroll(client, csrf, course["id"], lecturer_id).status_code == 422
    created = enroll(client, csrf, course["id"], student_id)
    assert created.status_code == 201
    item = created.json()
    assert item["status"] == "active" and item["removed_at"] is None and item["enrolled_at"].endswith("Z")
    assert set(item["student"]) == {"id", "display_name", "email"}
    assert enroll(client, csrf, course["id"], student_id).status_code == 409
    matched = client.post(URL + "/lookup", headers=csrf, json=lookup).json()
    assert matched["enrollment_id"] == item["id"] and matched["enrollment_status"] == "active"


def test_directory_search_filters_and_course_profile(roster):
    client, csrf, course, student_id, _, _ = roster
    alternate = create_course(client, csrf, code="NET321")
    item = enroll(client, csrf, course["id"], student_id).json()
    assert enroll(client, csrf, alternate["id"], student_id).status_code == 201
    for text in ("fictional", "student@example.test"):
        assert client.get(URL, params={"q": text, "course_id": course["id"], "status": "active"}).json() == [item]
    assert client.get(URL, params={"q": "%"}).json() == []
    assert client.get(URL, params={"status": "removed"}).json() == []
    for parent, text in [(course, "Describe IPv4 addressing."), (alternate, "Describe wireless propagation.")]:
        response = client.post(f"/api/v1/courses/{parent['id']}/objectives", headers=csrf, json={"text": text})
        assert response.status_code == 201
    profile = client.get(URL + "/" + item["id"])
    assert profile.status_code == 200 and profile.headers["Cache-Control"] == "no-store"
    assert [objective["text"] for objective in profile.json()["objectives"]] == ["Describe IPv4 addressing."]
    assert [event["action"] for event in profile.json()["history"]] == ["enrolled"]
    assert "progress" not in profile.json() and "agent" not in profile.json()


def test_removal_restoration_and_account_preservation(roster):
    client, csrf, course, student_id, _, engine = roster
    item = enroll(client, csrf, course["id"], student_id).json()
    path = URL + "/" + item["id"]
    for _ in range(2):
        removed = client.post(path + "/remove", headers=csrf)
        assert removed.status_code == 200 and removed.json()["status"] == "removed"
        assert removed.json()["removed_at"].endswith("Z")
    assert client.get(URL, params={"status": "active"}).json() == []
    assert len(client.get(URL, params={"status": "removed"}).json()) == 1
    assert enroll(client, csrf, course["id"], student_id).status_code == 409
    for _ in range(2):
        restored = client.post(path + "/restore", headers=csrf)
        assert restored.status_code == 200 and restored.json()["removed_at"] is None
        assert restored.json()["enrolled_at"] == item["enrolled_at"]
    assert [event["action"] for event in client.get(path).json()["history"]] == ["restored", "removed", "enrolled"]
    with Session(engine) as db:
        assert db.get(User, student_id).is_active
        assert db.get(CourseEnrollment, item["id"]).student_id == student_id


def test_archived_courses_are_read_only(roster):
    client, csrf, course, student_id, _, _ = roster
    item = enroll(client, csrf, course["id"], student_id).json()
    course_path = "/api/v1/courses/" + course["id"]
    path = URL + "/" + item["id"]
    assert client.post(path + "/remove", headers=csrf).status_code == 200
    assert client.post(course_path + "/archive", headers=csrf).status_code == 200
    assert client.get(path).json()["course_status"] == "archived"
    assert client.get(URL, params={"course_id": course["id"]}).status_code == 200
    assert client.post(path + "/remove", headers=csrf).status_code == 409
    assert client.post(path + "/restore", headers=csrf).status_code == 409
    assert enroll(client, csrf, course["id"], student_id).status_code == 409
    assert client.post(URL + "/lookup", headers=csrf, json={"course_id": course["id"], "email": "student@example.test"}).status_code == 409
    assert client.post(course_path + "/restore", headers=csrf).status_code == 200
    assert client.post(path + "/restore", headers=csrf).status_code == 200


def test_auth_csrf_and_isolation(store):
    settings, engine = store
    with TestClient(create_app(settings)) as owner, TestClient(create_app(settings)) as other:
        assert other.get(URL).status_code == 401
        assert other.post(URL, json={}).status_code == 401
        other_csrf = login(other, "student@example.test")
        assert other.get(URL).status_code == 403
        assert other.post(URL + "/lookup", headers=other_csrf, json={}).status_code == 403
        csrf = login(owner)
        course = create_course(owner, csrf)
        with Session(engine) as db:
            student_id = db.scalar(select(User.id).where(User.email == "student@example.test"))
        assert enroll(owner, {}, course["id"], student_id).status_code == 403
        item = enroll(owner, csrf, course["id"], student_id).json()
        path = URL + "/" + item["id"]
        assert owner.post(path + "/remove").status_code == 403
        other_csrf = login(other, "second@example.test")
        assert other.get(URL).json() == []
        assert other.get(URL, params={"course_id": course["id"]}).status_code == 404
        assert other.get(path).status_code == 404
        assert other.post(path + "/remove", headers=other_csrf).status_code == 404
        assert other.post(path + "/restore", headers=other_csrf).status_code == 404
        assert enroll(other, other_csrf, course["id"], student_id).status_code == 404
        assert other.post(URL + "/lookup", headers=other_csrf, json={"course_id": course["id"], "email": "student@example.test"}).status_code == 404


def test_demo_seed_keeps_removed_enrollments(store, monkeypatch):
    _, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", "fictional-tests-only")
    with Session(engine) as db:
        seed(db)
        accounts = {user.email: user.id for user in db.scalars(select(User).where(User.email.in_([email for email, _ in DEMO_STUDENTS])))}
        assert len(accounts) == 3
        items = db.scalars(select(CourseEnrollment).where(CourseEnrollment.course_id == DEMO_COURSE_ID)).all()
        assert len(items) == 3
        item = items[0]
        item.status, item.removed_at = "removed", item.updated_at
        db.commit()
        seed(db)
        assert db.get(CourseEnrollment, item.id).status == "removed"
        assert len(db.scalars(select(CourseEnrollment).where(CourseEnrollment.course_id == DEMO_COURSE_ID)).all()) == 3
        assert len(db.scalars(select(EnrollmentEvent)).all()) == 3
