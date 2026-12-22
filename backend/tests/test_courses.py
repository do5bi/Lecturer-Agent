from datetime import timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import COOKIE_NAME, passwords, token_digest
from app.core.config import Settings
from app.core.database import build_engine
from app.core.identity import User, UserSession, utc_now
from app.main import create_app
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective
from app.seed_development import DEMO_COURSE_ID, DEV_EMAIL, seed


PASSWORD = "fictional-tests-only"
LOGIN_HEADER = {"X-Lecturer-Request": "1"}
COURSE = {
    "name": "Applied Networks", "code": "net310", "description": "Addressing and configuration",
    "semester": "Semester 1", "academic_year": "2026/2027",
}


@pytest.fixture(scope="module")
def test_hash():
    return passwords.hash(PASSWORD)


@pytest.fixture
def store(tmp_path, monkeypatch, test_hash):
    url = f"sqlite:///{(tmp_path / 'courses.sqlite3').as_posix()}"
    monkeypatch.setenv("LECTURER_AGENT_DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    settings = Settings(database_url=url)
    engine = build_engine(url)
    with Session(engine) as db:
        db.add_all(User(email=email, display_name=name, role=role, password_hash=test_hash) for email, name, role in (
            ("first@example.test", "First Lecturer", "lecturer"),
            ("second@example.test", "Second Lecturer", "lecturer"),
            ("student@example.test", "Fictional Student", "student"),
        ))
        db.commit()
    try:
        yield settings, engine
    finally:
        engine.dispose()


def login(client, email="first@example.test"):
    response = client.post("/api/v1/auth/login", headers=LOGIN_HEADER, json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def create_course(client, headers, **fields):
    response = client.post("/api/v1/courses", json=COURSE | fields, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_login_session_and_logout(store):
    settings, engine = store
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/auth/session").status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": "first@example.test", "password": PASSWORD}).status_code == 403
        assert client.post("/api/v1/auth/login", headers=LOGIN_HEADER, json={"email": "first@example.test", "password": "wrong-password"}).status_code == 401
        csrf = login(client, " FIRST@EXAMPLE.TEST ")
        assert client.get("/api/v1/auth/session").json()["user"]["role"] == "lecturer"
        token = client.cookies.get(COOKIE_NAME)
        with Session(engine) as db:
            row = db.get(UserSession, token_digest(token))
            assert row is not None
            assert row.token_hash != token
            assert row.expires_at > utc_now()
            assert db.get(User, row.user_id).password_hash.startswith("$argon2id$")
        assert client.post("/api/v1/auth/logout").status_code == 403
        assert client.post("/api/v1/auth/logout", headers=csrf).status_code == 204
        assert client.get("/api/v1/auth/session", headers={"Cookie": f"{COOKIE_NAME}={token}"}).status_code == 401


def test_expired_session_and_invalid_password_input(store):
    settings, engine = store
    with TestClient(create_app(settings)) as client:
        large = "never-return-this-" * 10
        invalid = client.post("/api/v1/auth/login", headers=LOGIN_HEADER, json={"email": "first@example.test", "password": large})
        assert invalid.status_code == 422
        assert "never-return-this" not in invalid.text
        login(client)
        with Session(engine) as db:
            row = db.get(UserSession, token_digest(client.cookies.get(COOKIE_NAME)))
            row.expires_at = utc_now() - timedelta(seconds=1)
            db.commit()
        assert client.get("/api/v1/courses").status_code == 401


def test_course_create_read_update_filters_and_archive(store):
    settings, _ = store
    with TestClient(create_app(settings)) as client:
        csrf = login(client)
        created = create_course(client, csrf)
        second = create_course(client, csrf, name="Routing Studio", code="NET311", semester="Summer")
        base = "/api/v1/courses/" + created["id"]
        assert created["code"] == "NET310"
        assert created["created_at"].endswith("Z")
        assert client.get(base).json()["objectives"] == []
        assert client.put(base, json=COURSE | {"name": "Applied Networking"}, headers=csrf).json()["name"] == "Applied Networking"
        assert [item["id"] for item in client.get("/api/v1/courses?q=CONFIGURATION&semester=Summer").json()] == [second["id"]]
        assert [item["id"] for item in client.get("/api/v1/courses?q=net310").json()] == [created["id"]]
        archive = client.post(base + "/archive", headers=csrf).json()
        assert archive["status"] == "archived"
        assert client.post(base + "/archive", headers=csrf).json()["archived_at"] == archive["archived_at"]
        assert [item["id"] for item in client.get("/api/v1/courses?status=archived").json()] == [created["id"]]
        assert client.put(base, json=COURSE, headers=csrf).status_code == 409
        restored = client.post(base + "/restore", headers=csrf).json()
        assert restored["status"] == "active" and restored["archived_at"] is None


def test_validation_conflicts_and_csrf(store):
    settings, _ = store
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/v1/courses", json=COURSE).status_code == 401
        csrf = login(client)
        assert client.post("/api/v1/courses", json=COURSE, headers={"X-CSRF-Token": "wrong"}).status_code == 403
        for override in ({"academic_year": "2026/2030"}, {"code": "invalid code"}, {"name": "  "}, {"lecturer_id": str(uuid4())}):
            assert client.post("/api/v1/courses", json=COURSE | override, headers=csrf).status_code == 422
        existing = create_course(client, csrf)
        assert client.post("/api/v1/courses", json=COURSE, headers=csrf).status_code == 409
        base = "/api/v1/courses/" + existing["id"]
        assert client.post(base + "/topics", json={"title": "Test", "week": 54}, headers=csrf).status_code == 422
        assert client.post(base + "/objectives", json={"text": " "}, headers=csrf).status_code == 422


def test_role_and_course_ownership_isolation(store):
    settings, _ = store
    with TestClient(create_app(settings)) as client:
        owner_headers = login(client)
        owner_course = create_course(client, owner_headers)
        base = "/api/v1/courses/" + owner_course["id"]
        topic = client.post(base + "/topics", json={"title": "Mask Lab", "week": 2}, headers=owner_headers).json()
        with TestClient(create_app(settings)) as other:
            other_headers = login(other, "second@example.test")
            other_course = create_course(other, other_headers)
            assert [course["id"] for course in other.get("/api/v1/courses").json()] == [other_course["id"]]
            assert other.get(base).status_code == 404
            assert other.put(base, json=COURSE, headers=other_headers).status_code == 404
            assert other.post(base + "/archive", headers=other_headers).status_code == 404
            assert other.post(base + "/topics", json={"title": "Unowned lab", "week": 3}, headers=other_headers).status_code == 404
            mismatch = f"/api/v1/courses/{other_course['id']}/topics/{topic['id']}/archive"
            assert other.post(mismatch, headers=other_headers).status_code == 404
        with TestClient(create_app(settings)) as student:
            login(student, "student@example.test")
            assert student.get("/api/v1/courses").status_code == 403


def test_topic_objective_archive_restore_and_restart(store):
    settings, _ = store
    with TestClient(create_app(settings)) as client:
        csrf = login(client)
        course = create_course(client, csrf)
        base = "/api/v1/courses/" + course["id"]
        topic = client.post(base + "/topics", json={"title": "Subnet Lab", "week": 2, "content": "Use /27 exercises."}, headers=csrf)
        objective = client.post(base + "/objectives", json={"text": "Explain prefix lengths."}, headers=csrf)
        assert topic.status_code == objective.status_code == 201
        topic_path = base + "/topics/" + topic.json()["id"]
        objective_path = base + "/objectives/" + objective.json()["id"]
        assert client.put(topic_path, json={"title": "CIDR Lab", "week": 4}, headers=csrf).json()["week"] == 4
        assert client.put(objective_path, json={"text": "Explain CIDR prefix lengths."}, headers=csrf).status_code == 200
        for url in (topic_path, objective_path):
            assert client.post(url + "/archive", headers=csrf).json()["archived_at"] is not None
            assert client.post(url + "/restore", headers=csrf).json()["archived_at"] is None
        assert client.post(base + "/archive", headers=csrf).status_code == 200
        assert client.post(base + "/topics", json={"title": "Blocked", "week": 3}, headers=csrf).status_code == 409
        assert client.post(base + "/restore", headers=csrf).status_code == 200
        token = client.cookies.get(COOKIE_NAME)
    with TestClient(create_app(settings)) as restarted:
        detail = restarted.get(base, headers={"Cookie": f"{COOKIE_NAME}={token}"})
        assert detail.status_code == 200
        assert detail.json()["topics"][0]["title"] == "CIDR Lab"
        assert detail.json()["objectives"][0]["text"] == "Explain CIDR prefix lengths."


def test_seed_is_idempotent_and_keeps_edits(store, monkeypatch):
    _, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        course = db.get(Course, DEMO_COURSE_ID)
        assert course.code == "NET302"
        course.name = "Updated demo course"
        db.commit()
        seed(db)
        assert db.get(Course, DEMO_COURSE_ID).name == "Updated demo course"
        assert db.scalar(select(func.count()).select_from(User).where(User.email == DEV_EMAIL)) == 1
        assert db.scalar(select(func.count()).select_from(CourseTopic).where(CourseTopic.course_id == DEMO_COURSE_ID)) == 7
        assert db.scalar(select(func.count()).select_from(LearningObjective).where(LearningObjective.course_id == DEMO_COURSE_ID)) == 5
        texts = set(db.scalars(select(LearningObjective.text).where(LearningObjective.course_id == DEMO_COURSE_ID)))
        assert any(text.startswith("Convert IPv4 octets between binary and decimal") for text in texts)
        assert any(text.startswith("Identify the network and host portions") for text in texts)
