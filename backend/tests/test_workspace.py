from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.api.auth import passwords
from app.core.identity import User
from app.main import create_app
from app.modules.lecturer.mission_models import LearningMission
from app.modules.lecturer import workspace_routes
from test_courses import LOGIN_HEADER, PASSWORD, create_course, login, store, test_hash
from test_missions import plan_item


BASE = "/api/v1/lecturer-workspace"
INBOX = BASE + "/notifications"
NOW = datetime(2026, 12, 1, 12)
NEW_PASSWORD = "fictional-password-rotation"


@pytest.fixture
def workspace(store, monkeypatch):
    settings, engine = store
    settings = settings.model_copy(update={"ai_provider": "disabled"})
    monkeypatch.setattr(workspace_routes, "utc_now", lambda: NOW)
    with TestClient(create_app(settings)) as client:
        csrf = login(client)
        course = create_course(client, csrf)
        yield client, csrf, course, settings, engine


def add_mission(engine, course, due, status="draft", published_at=NOW):
    with Session(engine) as db:
        mission = LearningMission(
            course_id=course["id"], title="Fictional mission", instructions="Compare routes.", due_at=due,
            status=status, published_at=published_at if status == "published" else None,
            archived_at=NOW if status == "archived" else None,
        )
        db.add(mission)
        db.flush()
        identifier = mission.id
        db.commit()
        return identifier


def refresh(client, csrf):
    response = client.post(INBOX + "/refresh", headers=csrf)
    assert response.status_code == 200, response.text
    return response.json()["unread"]


def items(client, **filters):
    response = client.get(INBOX, params=filters)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def test_real_events_without_provider_and_concurrent_duplicate_prevention(workspace):
    client, csrf, course, _, engine = workspace
    draft = add_mission(engine, course, NOW - timedelta(hours=1))
    published = add_mission(engine, course, NOW + timedelta(days=2), "published")
    assert items(client)["total"] == 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        assert list(pool.map(lambda _: refresh(client, csrf), range(3))) == [4, 4, 4]
    rows = items(client)["items"]
    assert len({item["id"] for item in rows}) == 4
    assert {item["title"] for item in rows} == {
        "High-priority teaching recommendation", "Learning mission deadline approaching",
        "Draft mission needs deadline review", "Mission published. Review its course listing",
    }
    assert {item["href"] for item in rows if item["category"] == "mission_deadlines"} == {
        f"/lecturer/missions/{draft}", f"/lecturer/missions/{published}",
    }
    assert all(item["course_id"] == course["id"] and item["created_at"].endswith("Z") for item in rows)
    assert all(set(item) == {"id", "course_id", "course_code", "category", "title", "href", "created_at", "read_at"} for item in rows)


def test_resolution_persists_and_has_a_stable_link(workspace):
    client, csrf, course, _, _ = workspace
    refresh(client, csrf)
    plan_item(client, csrf, course["id"], "objectives", "Compute a subnet mask.")
    route = f"/api/v1/courses/{course['id']}/recommendations"
    snapshot = client.post(route + "/refresh", headers=csrf).json()
    resolved = next(item for item in snapshot["recommendations"] if item["status"] == "resolved")
    assert refresh(client, csrf) == refresh(client, csrf) == 1
    notice = items(client)["items"][0]
    assert notice["title"] == "Teaching recommendation resolved"
    assert notice["href"].endswith("&recommendation=" + resolved["id"])


def test_deadline_boundaries_and_archived_missions(workspace):
    client, csrf, course, _, engine = workspace
    boundary = NOW + timedelta(days=3)
    expected = [
        add_mission(engine, course, boundary, "published", NOW - timedelta(days=8)),
        add_mission(engine, course, boundary),
    ]
    add_mission(engine, course, NOW, "published", NOW - timedelta(days=8))
    add_mission(engine, course, boundary + timedelta(seconds=1), "published", NOW - timedelta(days=8))
    add_mission(engine, course, boundary + timedelta(seconds=1))
    add_mission(engine, course, NOW, "archived")
    add_mission(engine, course, None)
    refresh(client, csrf)
    assert {row["href"].split("/")[-1] for row in items(client, category="mission_deadlines")["items"]} == set(expected)
    assert not items(client, category="course_activity")["items"]


def test_read_actions_pagination_and_persistence_after_login(workspace):
    client, csrf, course, settings, engine = workspace
    for _ in range(3):
        add_mission(engine, course, NOW)
    count = refresh(client, csrf)
    first = items(client, offset=0, limit=1)
    second = items(client, offset=1, limit=1)
    assert first["total"] == second["total"] == count
    assert first["items"] != second["items"]
    item = first["items"][0]
    path = INBOX + f"/{item['id']}/read"
    assert client.patch(path, headers=csrf).json()["unread"] == count - 1
    assert client.patch(path, headers=csrf).json()["unread"] == count - 1
    with TestClient(create_app(settings)) as second_client:
        second_csrf = login(second_client)
        assert items(second_client, unread=True)["total"] == count - 1
        assert second_client.get(INBOX + "/unread-count").json() == {"unread": count - 1}
        assert second_client.post(INBOX + "/read-all", headers=second_csrf, json={}).json() == {"unread": 0}
    assert items(client, unread=True)["total"] == 0
    assert all(row["read_at"] for row in items(client)["items"])


def test_preferences_control_generation_and_are_scoped(workspace):
    client, csrf, course, settings, engine = workspace
    add_mission(engine, course, NOW + timedelta(days=1), "published")
    changed = {"appearance": "dark", "recommendations": False, "mission_deadlines": False,
               "course_activity": False, "sounds": True}
    assert client.patch(BASE + "/preferences", headers=csrf, json=changed).json() == changed
    assert refresh(client, csrf) == 0
    with TestClient(create_app(settings)) as other:
        other_csrf = login(other, "second@example.test")
        assert other.get(BASE + "/preferences").json() == {
            "appearance": "system", "recommendations": True, "mission_deadlines": True,
            "course_activity": True, "sounds": False,
        }
        assert refresh(other, other_csrf) == 0
        login(other)
        assert other.get(BASE + "/preferences").json() == changed
    assert client.patch(BASE + "/preferences", headers=csrf, json={"mission_deadlines": True}).status_code == 200
    assert refresh(client, csrf) == 1
    assert [row["category"] for row in items(client)["items"]] == ["mission_deadlines"]


def test_archived_course_history_and_cross_user_isolation(workspace):
    client, csrf, course, settings, engine = workspace
    mission = add_mission(engine, course, NOW)
    refresh(client, csrf)
    item = next(row for row in items(client)["items"] if row["category"] == "mission_deadlines")
    assert client.post(f"/api/v1/courses/{course['id']}/archive", headers=csrf).status_code == 200
    add_mission(engine, course, NOW + timedelta(days=1))
    assert refresh(client, csrf) == 2
    assert items(client, course_id=course["id"])["total"] == 2
    assert client.get(f"/api/v1/missions/{mission}").status_code == 200
    with TestClient(create_app(settings)) as other:
        other_csrf = login(other, "second@example.test")
        assert items(other, course_id=course["id"])["total"] == 0
        assert other.patch(INBOX + f"/{item['id']}/read", headers=other_csrf).status_code == 404
        assert other.post(INBOX + "/read-all", headers=other_csrf, json={}).json() == {"unread": 0}
        assert other.get(f"/api/v1/missions/{mission}").status_code == 404
    assert client.get(INBOX + "/unread-count").json() == {"unread": 2}


def test_profile_update_and_immutable_identity(workspace):
    client, csrf, _, settings, _ = workspace
    profile = client.get(BASE + "/profile").json()
    update = client.patch(BASE + "/profile", headers=csrf, json={"display_name": "  Fictional Professor  "})
    assert update.json() == profile | {"display_name": "Fictional Professor"}
    assert client.get("/api/v1/auth/session").json()["user"] == update.json()
    for fields in ({"email": "different@example.test"}, {"role": "student"}, {"id": "another-owner"}):
        assert client.patch(BASE + "/profile", headers=csrf, json={"display_name": "Test"} | fields).status_code == 422
    with TestClient(create_app(settings)) as other:
        login(other, "second@example.test")
        assert other.get(BASE + "/profile").json()["display_name"] == "Second Lecturer"


def test_password_change_revokes_all_sessions_and_preserves_other_lecturer(workspace):
    client, csrf, _, settings, engine = workspace
    with TestClient(create_app(settings)) as other_session, TestClient(create_app(settings)) as other_lecturer:
        login(other_session)
        login(other_lecturer, "second@example.test")
        body = {"current_password": PASSWORD, "new_password": NEW_PASSWORD, "confirmation": NEW_PASSWORD}
        assert client.post(BASE + "/password", headers=csrf, json=body | {"current_password": "wrong"}).status_code == 400
        assert client.post(BASE + "/password", headers=csrf, json=body | {"confirmation": "different-password"}).status_code == 400
        assert client.get(BASE + "/profile").status_code == 200
        result = client.post(BASE + "/password", headers=csrf, json=body)
        assert result.status_code == 204 and "Max-Age=0" in result.headers["set-cookie"]
        assert client.get(BASE + "/profile").status_code == 401
        assert other_session.get(BASE + "/profile").status_code == 401
        assert other_lecturer.get(BASE + "/profile").status_code == 200
        credentials = {"email": "first@example.test", "password": PASSWORD}
        assert client.post("/api/v1/auth/login", headers=LOGIN_HEADER, json=credentials).status_code == 401
        assert client.post("/api/v1/auth/login", headers=LOGIN_HEADER,
                           json=credentials | {"password": NEW_PASSWORD}).status_code == 200
        with Session(engine) as db:
            digest = db.scalar(select(User.password_hash).where(User.email == credentials["email"]))
            assert digest.startswith("$argon2id$") and passwords.verify(NEW_PASSWORD, digest)


@pytest.mark.parametrize("path,method,body", [
    ("/notifications/refresh", "POST", None),
    ("/notifications/read-all", "POST", {}),
    ("/notifications/98e34728-7262-474e-b460-285c886cb87b/read", "PATCH", None),
    ("/preferences", "PATCH", {"appearance": "dark"}),
    ("/profile", "PATCH", {"display_name": "Fictional"}),
    ("/password", "POST", {"current_password": PASSWORD, "new_password": NEW_PASSWORD, "confirmation": NEW_PASSWORD}),
])
def test_mutation_requires_auth_role_and_csrf(workspace, path, method, body):
    client, _, _, settings, _ = workspace
    assert client.request(method, BASE + path, json=body).status_code == 403
    with TestClient(create_app(settings)) as other:
        assert other.get(INBOX).status_code == 401
        assert other.request(method, BASE + path, json=body).status_code == 401
        student = login(other, "student@example.test")
        assert other.get(INBOX).status_code == 403
        assert other.request(method, BASE + path, json=body, headers=student).status_code == 403


def test_input_validation_and_secret_redaction(workspace):
    client, csrf, _, _, _ = workspace
    assert client.get(INBOX + "?limit=51&course_id=bad&category=invalid").status_code == 422
    for data in ({"appearance": "pastel"}, {"sounds": "true"}, {"private": True}):
        assert client.patch(BASE + "/preferences", headers=csrf, json=data).status_code == 422
    assert client.patch(BASE + "/profile", headers=csrf, json={"display_name": " "}).status_code == 422
    marker = "fictional-overlong-password" * 6
    bad = client.post(BASE + "/password", headers=csrf,
                      json={"current_password": marker, "new_password": "short", "confirmation": "short"})
    assert bad.status_code == 422 and marker not in bad.text
    assert client.post(INBOX + "/read-all", headers=csrf, json={"before": "2026-12-01T00:00:00"}).status_code == 422


def test_only_new_tables_removed_on_downgrade(store):
    _, engine = store
    tables = {"lecturer_preferences", "lecturer_notifications"}
    config = Config("alembic.ini")
    assert tables <= set(inspect(engine).get_table_names())
    command.downgrade(config, "0008_teaching_recommendations")
    remaining = set(inspect(engine).get_table_names())
    assert not (tables & remaining)
    assert {"users", "lecturer_recommendations", "learning_missions"} <= remaining
    command.upgrade(config, "head")
    command.check(config)
    assert tables <= set(inspect(engine).get_table_names())
