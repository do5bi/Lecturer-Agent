import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from test_courses import create_course, login, store, test_hash


BASE = "/api/v1/academic-policies/"
EXAMS = {"official_quizzes", "midterm_examinations", "final_examinations"}


@pytest.fixture
def client_and_courses(store):
    settings, _ = store
    with TestClient(create_app(settings)) as client:
        csrf = login(client)
        first = create_course(client, csrf)
        second = create_course(client, csrf, code="NET311")
        yield client, csrf, first, second


def policies(client, course):
    response = client.get(BASE + course["id"])
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    return {policy["activity"]: policy for policy in response.json()["policies"]}


def test_defaults_and_course_isolation(client_and_courses):
    client, csrf, first, second = client_and_courses
    initial = policies(client, first)
    assert len(initial) == 8
    assert initial["lecture_revision"]["effective"] == {"level": "full_assistance", "reason": "recommended"}
    assert initial["individual_assignments"]["effective"] == {"level": "guided_hints", "reason": "recommended"}
    assert initial["practice_quizzes"]["effective"] == {"level": "disabled", "reason": "unconfigured"}
    assert initial["practice_quizzes"]["recommended_level"] is None
    for key in EXAMS:
        assert initial[key]["protected_assessment"]
        assert initial[key]["effective"] == {"level": "disabled", "reason": "protected_assessment"}
    root = BASE + first["id"]
    created = client.post(root, headers=csrf, json={
        "activity": "group_projects", "level": "conceptual_guidance", "explanation": " Work together. ",
        "instructions": "Discuss tradeoffs.", "confirmed": True,
    })
    assert created.status_code == 201
    details = client.get(root + "/group_projects").json()
    assert details == created.json()
    assert details["explanation"] == "Work together."
    assert details["instructions"] == "Discuss tradeoffs."
    assert details["updated_at"].endswith("Z") and details["revision"] == 1
    assert details["effective"] == {"level": "conceptual_guidance", "reason": "configured"}
    assert policies(client, second)["group_projects"]["configured_level"] is None


def test_confirmation_is_required_and_assessment_remains_disabled(client_and_courses):
    client, csrf, course, _ = client_and_courses
    path = BASE + course["id"] + "/official_quizzes"
    payload = {"level": "full_assistance", "revision": 0}
    for value in ({}, {"confirmed": False}, {"confirmed": "true"}, {"confirmed": 1}):
        assert client.put(path, headers=csrf, json=payload | value).status_code == 422
    assert client.get(path).json()["configured_level"] is None
    response = client.put(path, headers=csrf, json=payload | {"confirmed": True})
    assert response.status_code == 200
    assert response.json()["configured_level"] == "full_assistance"
    assert response.json()["effective"] == {"level": "disabled", "reason": "protected_assessment"}
    assert client.put(path, headers=csrf, json=payload | {"confirmed": True}).status_code == 409


def test_restore_preserves_update_history_and_prevents_stale_writes(client_and_courses):
    client, csrf, course, second = client_and_courses
    root = BASE + course["id"]
    second_root = BASE + second["id"]
    value = {"level": "disabled", "explanation": "Local limit.", "instructions": "Use examples.", "confirmed": True, "revision": 0}
    assert client.put(root + "/lecture_revision", headers=csrf, json=value).status_code == 200
    assert client.put(root + "/group_projects", headers=csrf, json=value).status_code == 200
    assert client.put(second_root + "/lecture_revision", headers=csrf, json=value).status_code == 200
    assert client.post(root + "/restore-defaults", headers=csrf, json={"confirmed": False}).status_code == 422
    assert client.post(root + "/restore-defaults", headers=csrf, json={"confirmed": True}).status_code == 200
    restored = policies(client, course)
    item = restored["lecture_revision"]
    assert item["configured_level"] is None and item["explanation"] == "" and item["instructions"] == ""
    assert item["effective"] == {"level": "full_assistance", "reason": "recommended"}
    assert item["revision"] == 2 and item["updated_at"].endswith("Z")
    assert restored["group_projects"]["effective"] == {"level": "disabled", "reason": "unconfigured"}
    assert policies(client, second)["lecture_revision"]["configured_level"] == "disabled"
    assert client.put(root + "/lecture_revision", headers=csrf, json=value | {"revision": 1}).status_code == 409
    assert client.put(root + "/lecture_revision", headers=csrf, json=value | {"revision": 2}).status_code == 200


def test_access_requires_lecturer_role_csrf_and_course_owner(store):
    settings, _ = store
    with TestClient(create_app(settings)) as owner, TestClient(create_app(settings)) as other:
        csrf = login(owner)
        course = create_course(owner, csrf)
        root = BASE + course["id"]
        assert other.get(root).status_code == 401
        student_csrf = login(other, "student@example.test")
        assert other.get(root).status_code == 403
        assert other.post(root + "/restore-defaults", headers=student_csrf, json={"confirmed": True}).status_code == 403
        lecturer_csrf = login(other, "second@example.test")
        body = {"level": "guided_hints", "confirmed": True, "revision": 0}
        assert other.get(root).status_code == 404
        assert other.get(root + "/lecture_revision").status_code == 404
        assert other.put(root + "/lecture_revision", headers=lecturer_csrf, json=body).status_code == 404
        assert other.post(root + "/restore-defaults", headers=lecturer_csrf, json={"confirmed": True}).status_code == 404
        assert owner.put(root + "/lecture_revision", json=body).status_code == 403


def test_validation_and_archived_course_is_read_only(client_and_courses):
    client, csrf, course, _ = client_and_courses
    root = BASE + course["id"]
    value = {"level": "guided_hints", "confirmed": True}
    assert client.post(root, headers=csrf, json=value | {"activity": "unknown"}).status_code == 422
    assert client.post(root, headers=csrf, json=value | {"activity": "group_projects", "level": "unlimited"}).status_code == 422
    assert client.post(root, headers=csrf, json=value | {"activity": "group_projects", "instructions": "x" * 4001}).status_code == 422
    assert client.get(root + "/unknown").status_code == 422
    create = value | {"activity": "group_projects"}
    assert client.post(root, headers=csrf, json=create).status_code == 201
    assert client.post(root, headers=csrf, json=create).status_code == 409
    assert client.post("/api/v1/courses/" + course["id"] + "/archive", headers=csrf).status_code == 200
    archived = policies(client, course)
    assert archived["lecture_revision"]["effective"] == {"level": "disabled", "reason": "archived_course"}
    assert archived["group_projects"]["configured_level"] == "guided_hints"
    assert client.put(root + "/group_projects", headers=csrf, json=value | {"revision": 1}).status_code == 409
    assert client.post(root, headers=csrf, json=create).status_code == 409
    assert client.post(root + "/restore-defaults", headers=csrf, json={"confirmed": True}).status_code == 409
