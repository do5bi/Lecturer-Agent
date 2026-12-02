import json

from fastapi.testclient import TestClient

from app.api.auth import password_work
from app.main import create_app
from test_courses import LOGIN_HEADER, PASSWORD, create_course, login, store, test_hash


def test_json_limit_preserves_maximum_mission_fields(store):
    settings, _ = store
    with TestClient(create_app(settings)) as client:
        csrf = login(client)
        course = create_course(client, csrf)
        content = json.dumps({
            "course_id": course["id"], "title": "Fictional long instructions",
            "description": "\U0001f4d8" * 4000, "instructions": "\U0001f4d8" * 12000,
        }).encode()
        response = client.post("/api/v1/missions", content=content,
                               headers={**csrf, "Content-Type": "application/json"})
        assert response.status_code == 201

        response = client.post("/api/v1/missions", content=json.dumps({"description": "x" * (256 * 1024)}),
                               headers={"Content-Type": "application/json"})
        assert response.status_code == 413
        assert response.headers["cache-control"] == "no-store"


def test_password_work_budget_and_normal_recovery(store):
    settings, _ = store
    credentials = {"email": "first@example.test", "password": PASSWORD}
    with TestClient(create_app(settings)) as client:
        with password_work(), password_work():
            busy = client.post("/api/v1/auth/login", headers=LOGIN_HEADER, json=credentials)
            assert busy.status_code == 429
            assert busy.headers["retry-after"] == "1"
            assert "set-cookie" not in busy.headers
        response = client.post("/api/v1/auth/login", headers=LOGIN_HEADER, json=credentials)
        assert response.status_code == 200


def test_pagination_ranges_return_validation_errors(store):
    settings, _ = store
    with TestClient(create_app(settings)) as client:
        csrf = login(client)
        course = create_course(client, csrf)
        route = f"/api/v1/lecturer-agent/courses/{course['id']}/conversations"
        created = client.post(route, json={"title": "Fictional conversation"}, headers=csrf)
        assert created.status_code == 201
        for url, parameter in [
            (route, "offset"),
            (route + "/" + created.json()["id"], "before"),
            ("/api/v1/lecturer-workspace/notifications", "offset"),
        ]:
            good = client.get(url, params={parameter: 1})
            bad = client.get(url, params={parameter: 2**63})
            assert good.status_code == 200
            assert bad.status_code == 422
