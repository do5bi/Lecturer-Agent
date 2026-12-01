from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json

from fastapi.testclient import TestClient
import httpx2 as httpx
import pytest

from app.main import create_app
from app.modules.lecturer.material_validation import MIME_TYPES
from test_courses import create_course, login, store, test_hash
from test_lecturer_agent import docx
from test_materials import upload
from test_missions import create as create_mission, plan_item
from test_ollama import AVAILABLE, completed, payload, provider


def endpoint(course):
    return f"/api/v1/courses/{course['id']}/recommendations"


def success(response):
    assert response.is_success, response.text
    return response.json()


def find(directory, rule):
    return next(item for item in directory["recommendations"] if item["rule_id"] == rule)


def refresh(client, csrf, course):
    return success(client.post(endpoint(course) + "/refresh", headers=csrf))


def review(client, csrf, course, item, action):
    return client.patch(f"{endpoint(course)}/{item['id']}", headers=csrf,
                        json={"action": action, "revision": item["revision"]})


def deadline(days):
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


@pytest.fixture
def records(store, tmp_path):
    settings, _ = store
    settings = settings.model_copy(update={"ai_provider": "", "material_storage_dir": tmp_path / "files"})
    with TestClient(create_app(settings)) as client:
        csrf = login(client)
        course = create_course(client, csrf)
        yield client, csrf, course, settings


def test_empty_course_lists_only_verified_record_gaps(records):
    client, csrf, course, _ = records
    response = client.get(endpoint(course))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["server-timing"].startswith("rules;dur=")
    data = response.json()
    assert data["analytics_available"] is False
    assert {item["rule_id"] for item in data["recommendations"]} == {
        "planning.no_objectives", "planning.no_topics", "materials.none", "enrollments.none_active", "policies.review_defaults",
    }
    assert all(item["evidence"][0]["kind"] == "course" and item["course_id"] == course["id"]
               for item in data["recommendations"])
    assert all(item["href"].startswith("/lecturer/") for item in data["recommendations"])
    assert [item["id"] for item in refresh(client, csrf, course)["recommendations"]] == [
        item["id"] for item in data["recommendations"]]


def test_dismiss_reopen_accept_and_resolve_without_editing_records(records):
    client, csrf, course, _ = records
    item = find(refresh(client, csrf, course), "planning.no_objectives")
    dismissed = success(review(client, csrf, course, item, "dismiss"))
    assert dismissed["status"] == "dismissed"
    assert find(refresh(client, csrf, course), "planning.no_objectives") == dismissed
    reopened = success(review(client, csrf, course, dismissed, "reopen"))
    accepted = success(review(client, csrf, course, reopened, "accept"))
    assert accepted["status"] == "accepted" and accepted["resolved_at"] is None
    assert success(client.get(f"/api/v1/courses/{course['id']}"))["objectives"] == []
    objective = plan_item(client, csrf, course["id"], "objectives", "Explain destination-based forwarding.")
    preview = find(success(client.get(endpoint(course))), "planning.no_objectives")
    assert preview["status"] == "resolved" and not preview["current"]
    resolved = find(refresh(client, csrf, course), "planning.no_objectives")
    assert resolved["id"] == item["id"] and resolved["resolved_at"].endswith("Z")
    assert [event["status"] for event in resolved["history"]] == ["pending", "dismissed", "pending", "accepted", "resolved"]
    assert review(client, csrf, course, resolved, "reopen").status_code == 409
    success(client.post(f"/api/v1/courses/{course['id']}/objectives/{objective}/archive", headers=csrf))
    returned = find(refresh(client, csrf, course), "planning.no_objectives")
    assert returned["id"] == item["id"] and returned["status"] == "pending" and returned["resolved_at"] is None


def test_persistence_after_restart_and_concurrent_updates(records):
    client, csrf, course, settings = records
    with ThreadPoolExecutor(max_workers=3) as executor:
        snapshots = list(executor.map(lambda _: refresh(client, csrf, course), range(3)))
        assert all(snapshot["recommendations"] == snapshots[0]["recommendations"] for snapshot in snapshots)
    item = find(snapshots[0], "materials.none")
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda action: review(client, csrf, course, item, action), ["accept", "dismiss"]))
    assert sorted(result.status_code for result in results) == [200, 409]
    saved = next(result.json() for result in results if result.status_code == 200)
    with TestClient(create_app(settings)) as restarted:
        login(restarted)
        assert success(restarted.get(f"{endpoint(course)}/{item['id']}")) == saved


def test_scope_csrf_and_archived_course(records):
    client, csrf, course, settings = records
    other_course = create_course(client, csrf, code="NET311")
    item = find(refresh(client, csrf, course), "materials.none")
    path = f"{endpoint(course)}/{item['id']}"
    for method, url, kwargs in (
        ("POST", endpoint(course) + "/refresh", {}),
        ("POST", path + "/analysis", {}),
        ("PATCH", path, {"json": {"action": "accept", "revision": item["revision"]}}),
    ):
        assert client.request(method, url, **kwargs).status_code == 403
    assert client.get(f"{endpoint(other_course)}/{item['id']}").status_code == 404
    assert client.post(f"{endpoint(other_course)}/{item['id']}/analysis", headers=csrf).status_code == 404
    assert client.patch(path, headers=csrf, json={"action":"accept","revision":0,"priority":"high"}).status_code == 422
    with TestClient(create_app(settings)) as second:
        assert second.get(path).status_code == 401
        login(second, "student@example.test")
        assert second.get(path).status_code == 403
        other_csrf = login(second, "second@example.test")
        assert second.get(path).status_code == 404
        assert second.post(path + "/analysis", headers=other_csrf).status_code == 404
    success(client.post(f"/api/v1/courses/{course['id']}/archive", headers=csrf))
    archived = success(client.get(endpoint(course)))
    assert archived["course_status"] == "archived"
    saved = find(archived, "materials.none")
    assert saved["status"] == "pending" and not saved["current"]
    assert client.post(endpoint(course) + "/refresh", headers=csrf).status_code == 409
    assert review(client, csrf, course, saved, "dismiss").status_code == 409
    assert client.post(path + "/analysis", headers=csrf).status_code == 409


def test_draft_urgency_boundaries_and_changed_evidence(records):
    client, csrf, course, _ = records
    pending = success(create_mission(client, csrf, course, due_at=deadline(3), instructions="Compare two paths."))
    success(create_mission(client, csrf, course, due_at=deadline(8), instructions="Compare two paths."))
    success(create_mission(client, csrf, course, instructions="Compare two paths."))
    first = refresh(client, csrf, course)["recommendations"][0]
    assert first["rule_id"] == "missions.draft_due" and first["priority"] == "high"
    assert first["evidence"][0]["id"] == f"mission:{pending['id']}" and "planned deadline" in first["description"]
    assert first["href"] == f"/lecturer/missions/{pending['id']}"
    success(review(client, csrf, course, first, "dismiss"))
    path = "/api/v1/missions/" + pending["id"]
    success(client.put(path, headers=csrf, json={"course_id": course["id"], "title": pending["title"],
                                                "instructions": pending["instructions"], "due_at": deadline(-1)}))
    snapshot = refresh(client, csrf, course)
    active = [item for item in snapshot["recommendations"] if item["rule_id"] == "missions.draft_due" and item["current"]]
    assert len(active) == 1 and active[0]["id"] != first["id"] and "passed" in active[0]["description"]
    assert success(client.get(f"{endpoint(course)}/{first['id']}"))["status"] == "resolved"
    success(client.post(path + "/publish", headers=csrf))
    assert not any(item["current"] and item["rule_id"] == "missions.draft_due"
                   for item in refresh(client, csrf, course)["recommendations"])


def test_material_and_mission_links_resolve_and_prepared_course_has_only_optional_strategy(records):
    client, csrf, course, _ = records
    scope = "/api/v1/courses/" + course["id"]
    topic = plan_item(client, csrf, course["id"], "topics", "Routing")
    later = plan_item(client, csrf, course["id"], "topics", "Forwarding")
    objective = plan_item(client, csrf, course["id"], "objectives", "Describe routing tables.")
    first = refresh(client, csrf, course)
    material = find(first, "materials.none")
    file = ("fictional.docx", docx("An illustrative exercise about routing."), MIME_TYPES["docx"])
    registered = success(upload(client, csrf, course, file=file, topic=topic))
    intermediate = refresh(client, csrf, course)
    assert find(intermediate, "materials.none")["status"] == "resolved"
    assert find(intermediate, "materials.topic_gap")["evidence"][0]["id"] == f"topic:{later}"
    topic_gap = find(intermediate, "missions.topic_gap")
    assert topic_gap["evidence"][0]["id"] == f"topic:{topic}"
    evidence = topic_gap["evidence"][1]
    assert evidence["href"] == f"/api/v1/materials/{registered['id']}/file"
    assert client.get(evidence["href"]).status_code == 200
    owner_settings = client.app.state.settings
    with TestClient(create_app(owner_settings)) as outsider:
        login(outsider, "second@example.test")
        assert outsider.get(evidence["href"]).status_code == 404
    for associated in [topic, later]:
        if associated == later:
            success(upload(client, csrf, course, file=file, topic=later))
        mission = success(create_mission(client, csrf, course, topic_id=associated, due_at=deadline(3), instructions="Compare paths."))
        path = "/api/v1/missions/" + mission["id"]
        success(client.post(path + "/publish", headers=csrf))
        assert find(refresh(client, csrf, course), "missions.objective_gap")["current"]
        success(client.put(path, headers=csrf, json={"course_id": course["id"], "topic_id": associated, "title": mission["title"],
                                                    "instructions": mission["instructions"], "due_at": mission["due_at"],
                                                    "objective_ids": [objective]}))
    student = success(client.post("/api/v1/enrollments/lookup", headers=csrf, json={
        "course_id": course["id"], "email": "student@example.test",
    }))
    success(client.post("/api/v1/enrollments", headers=csrf, json={"course_id": course["id"], "student_id": student["student"]["id"]}))
    success(client.post("/api/v1/academic-policies/" + course["id"], headers=csrf, json={
        "activity":"practice_quizzes","level":"disabled","confirmed":True,
    }))
    current = [item for item in refresh(client, csrf, course)["recommendations"] if item["current"]]
    assert [item["rule_id"] for item in current] == ["strategy.objective_activity"]
    assert current[0]["origin"] == "teaching_suggestion"
    assert success(client.get(scope))["objectives"][0]["id"] == objective
    assert success(client.get(f"{endpoint(course)}/{material['id']}"))["status"] == "resolved"


@pytest.mark.parametrize("case", ["offline", "malformed", "fabricated", "unsupported", "valid"])
def test_analysis_is_explicit_scoped_validated_and_read_only(records, case):
    client, csrf, course, settings = records
    path = endpoint(course)
    item = find(refresh(client, csrf, course), "planning.no_objectives")
    calls = []

    def handler(request):
        if case == "offline":
            raise httpx.ConnectError("Fixture offline", request=request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json=AVAILABLE)
        arguments = json.loads(request.content)
        calls.append(arguments)
        context = json.loads(arguments["messages"][1]["content"])
        assert not context["recent_turns"]
        assert {source["kind"] for source in context["sources"]} == {"course", "policy"}
        assert all("href" not in source for source in context["sources"])
        policy = next(source for source in context["sources"] if source["kind"] == "policy")
        assert "official quizzes: disabled" in policy["excerpt"]
        source = next(source for source in context["sources"] if source["kind"] == "course")
        if case == "malformed":
            return completed("{")
        if case == "fabricated":
            return completed(json.dumps(payload("Consider a worked exercise.", ["invented-reference"])))
        message = "42% of students passed the assessment." if case == "unsupported" else "Consider a short instructor-led example before setting objectives."
        return completed(json.dumps(payload(message, [source["id"]])))

    with TestClient(create_app(settings, lecturer_provider=provider(handler))) as ai:
        auth = login(ai)
        assert find(success(ai.get(path)), "planning.no_objectives")["status"] == "pending"
        assert not calls
        result = success(ai.post(f"{path}/{item['id']}/analysis", headers=auth))
        if case == "valid":
            assert result["result"]["mode"] == "model" and not result["reused"]
            assert result["result"]["cited_ids"] == [item["evidence"][0]["id"]]
            assert success(ai.post(f"{path}/{item['id']}/analysis", headers=auth))["reused"]
            assert len(calls) == 1
            success(ai.post("/api/v1/academic-policies/" + course["id"], headers=auth, json={
                "activity":"practice_quizzes","level":"conceptual_guidance","confirmed":True,
            }))
            assert success(ai.get(f"{path}/{item['id']}"))["analysis"] is None
            assert not success(ai.post(f"{path}/{item['id']}/analysis", headers=auth))["reused"]
            assert len(calls) == 2
        else:
            assert result["result"]["mode"] == "provider_unavailable" and not result["result"]["cited_ids"]
        after = find(success(ai.get(path)), "planning.no_objectives")
        assert after["revision"] == item["revision"] and after["status"] == item["status"]
        assert success(ai.get(f"/api/v1/courses/{course['id']}"))["objectives"] == []
