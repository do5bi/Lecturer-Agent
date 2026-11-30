import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.main import create_app
from app.modules.lecturer.mission_models import MissionObjective
from test_courses import create_course, login, store, test_hash


URL = "/api/v1/missions"
DUE = "2026-12-10T15:30:00+03:00"


@pytest.fixture
def missions(store):
    settings, engine = store
    with TestClient(create_app(settings)) as client:
        csrf = login(client)
        course = create_course(client, csrf)
        yield client, csrf, course, engine


def plan_item(client, csrf, course_id, kind, value):
    body = {"title": value, "week": 1} if kind == "topics" else {"text": value}
    response = client.post(f"/api/v1/courses/{course_id}/{kind}", headers=csrf, json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create(client, csrf, course, **fields):
    return client.post(URL, headers=csrf, json={"course_id": course["id"], "title": "Subnetting worksheet", **fields})


def test_draft_detail_filter_and_edit(missions):
    client, csrf, course, _ = missions
    other = create_course(client, csrf, code="NET311")
    topic = plan_item(client, csrf, course["id"], "topics", "Subnetting")
    objective = plan_item(client, csrf, course["id"], "objectives", "Explain the address range.")
    result = create(client, csrf, course, topic_id=topic, objective_ids=[objective], due_at=DUE)
    assert result.status_code == 201
    mission = result.json()
    assert mission["status"] == "draft" and mission["published_at"] is None
    assert mission["due_at"] == "2026-12-10T12:30:00Z"
    assert [item["id"] for item in mission["objectives"]] == [objective]
    path = URL + "/" + mission["id"]
    assert client.get(path).json() == mission
    assert client.get(path).headers["Cache-Control"] == "no-store"
    for params, length in [({"q": "worksheet", "course_id": course["id"], "status": "draft"}, 1),
                           ({"course_id": other["id"]}, 0), ({"status": "published"}, 0), ({"q": "%"}, 0)]:
        results = client.get(URL, params=params).json()
        assert len(results) == length
        if results:
            assert results[0]["topic_title"] == "Subnetting" and "instructions" not in results[0]
    new_objective = plan_item(client, csrf, other["id"], "objectives", "Explain switching decisions.")
    edited = client.put(path, headers=csrf, json={
        "course_id": other["id"], "title": "Switching worksheet", "instructions": "Compare two frames.",
        "description": "Practice exercise", "objective_ids": [new_objective], "due_at": DUE,
    })
    assert edited.status_code == 200
    assert edited.json()["course_id"] == other["id"] and edited.json()["topic_id"] is None
    assert [item["id"] for item in edited.json()["objectives"]] == [new_objective]


def test_publish_archive_restore_and_republish(missions):
    client, csrf, course, _ = missions
    target = create(client, csrf, course).json()
    path = URL + "/" + target["id"]
    assert client.post(path + "/publish", headers=csrf).status_code == 422
    payload = {"course_id": course["id"], "title": target["title"], "instructions": "Show address ranges.", "due_at": DUE}
    assert client.put(path, headers=csrf, json=payload).status_code == 200
    published = client.post(path + "/publish", headers=csrf).json()
    assert published["status"] == "published" and published["published_at"].endswith("Z")
    assert client.post(path + "/publish", headers=csrf).json()["published_at"] == published["published_at"]
    assert client.put(path, headers=csrf, json=payload | {"instructions": " "}).status_code == 422
    assert client.put(path, headers=csrf, json=payload | {"title": "Updated mission"}).json()["status"] == "published"
    other = create_course(client, csrf, code="NET311")
    assert client.put(path, headers=csrf, json=payload | {"course_id": other["id"]}).status_code == 409
    archived = client.post(path + "/archive", headers=csrf).json()
    assert archived["status"] == "archived" and archived["archived_at"].endswith("Z")
    assert client.get(URL, params={"status": "published"}).json() == []
    assert client.put(path, headers=csrf, json=payload).status_code == 409
    assert client.post(path + "/publish", headers=csrf).status_code == 409
    draft = client.post(path + "/restore", headers=csrf).json()
    assert draft["status"] == "draft" and draft["archived_at"] is None
    assert draft["title"] == "Updated mission" and draft["published_at"] == published["published_at"]
    assert client.post(path + "/publish", headers=csrf).json()["status"] == "published"


def test_rejects_mismatched_archived_and_duplicate_plan_items(missions):
    client, csrf, course, _ = missions
    other = create_course(client, csrf, code="NET311")
    other_topic = plan_item(client, csrf, other["id"], "topics", "Other topic")
    other_objective = plan_item(client, csrf, other["id"], "objectives", "Other learning objective.")
    objective = plan_item(client, csrf, course["id"], "objectives", "Explain routing decisions.")
    assert create(client, csrf, course, topic_id=other_topic).status_code == 422
    assert create(client, csrf, course, objective_ids=[other_objective]).status_code == 422
    assert create(client, csrf, course, objective_ids=[objective, objective]).status_code == 422
    assert create(client, csrf, course, due_at="2026-12-10T15:30:00").status_code == 422
    assert create(client, csrf, course, title=" ").status_code == 422
    assert create(client, csrf, course, status="published").status_code == 422
    item = create(client, csrf, course, objective_ids=[objective], due_at=DUE, instructions="Compare routes.").json()
    assert client.post(f"/api/v1/courses/{course['id']}/objectives/{objective}/archive", headers=csrf).status_code == 200
    assert client.get(URL + "/" + item["id"]).json()["objectives"][0]["archived_at"] is not None
    assert client.post(URL + "/" + item["id"] + "/publish", headers=csrf).status_code == 422


def test_archived_courses_remain_read_only(missions):
    client, csrf, course, _ = missions
    mission = create(client, csrf, course, due_at=DUE, instructions="Compare routes.").json()
    path = URL + "/" + mission["id"]
    assert client.post(path + "/archive", headers=csrf).status_code == 200
    assert client.post("/api/v1/courses/" + course["id"] + "/archive", headers=csrf).status_code == 200
    assert client.get(path).json()["course_status"] == "archived"
    assert client.get(URL, params={"course_id": course["id"]}).status_code == 200
    assert create(client, csrf, course).status_code == 409
    for action in ("publish", "archive", "restore"):
        assert client.post(path + "/" + action, headers=csrf).status_code == 409
    assert client.put(path, headers=csrf, json={"course_id": course["id"], "title": "Changed"}).status_code == 409


def test_mission_role_csrf_and_ownership(store):
    settings, _ = store
    with TestClient(create_app(settings)) as owner, TestClient(create_app(settings)) as other:
        assert other.get(URL).status_code == 401
        student_csrf = login(other, "student@example.test")
        assert other.get(URL).status_code == 403
        assert other.post(URL, headers=student_csrf, json={}).status_code == 403
        csrf = login(owner)
        course = create_course(owner, csrf)
        assert create(owner, {}, course).status_code == 403
        item = create(owner, csrf, course).json()
        path = URL + "/" + item["id"]
        assert owner.post(path + "/publish").status_code == 403
        foreign_csrf = login(other, "second@example.test")
        other_course = create_course(other, foreign_csrf)
        assert other.get(URL).json() == []
        assert other.get(URL, params={"course_id": course["id"]}).status_code == 404
        assert other.get(path).status_code == 404
        assert create(other, foreign_csrf, course).status_code == 404
        assert owner.put(path, headers=csrf, json={"course_id": other_course["id"], "title": "Moved"}).status_code == 404
        for action in ("publish", "archive", "restore"):
            assert other.post(path + "/" + action, headers=foreign_csrf).status_code == 404


def test_database_enforces_mission_objective_course(missions):
    client, csrf, course, engine = missions
    other = create_course(client, csrf, code="NET311")
    objective = plan_item(client, csrf, other["id"], "objectives", "Other learning objective.")
    mission = create(client, csrf, course).json()
    with Session(engine) as db:
        db.add(MissionObjective(mission_id=mission["id"], course_id=course["id"], objective_id=objective))
        with pytest.raises(IntegrityError):
            db.commit()
