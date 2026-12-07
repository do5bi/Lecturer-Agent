from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.ai_agent.models import StudentAgent
from app.modules.lecturer.enrollment_models import CourseEnrollment
from test_courses import create_course, login, store, test_hash


def course_agent_path(course_id):
    return f"/api/v1/student/courses/{course_id}/agent"


def test_student_agent_lifecycle(store):
    settings, engine = store
    app = create_app(settings)
    with TestClient(app) as lecturer, TestClient(app) as student:
        lecturer_headers = login(lecturer)
        course = create_course(lecturer, lecturer_headers)
        other = create_course(lecturer, lecturer_headers, code="NET311")
        path = course_agent_path(course["id"])
        assert student.get(path).status_code == 401
        assert lecturer.get(path).status_code == 403

        student_headers = login(student, "student@example.test")
        assert student.get(path).status_code == 404
        student_id = student.get("/api/v1/auth/session").json()["user"]["id"]
        row = lecturer.post("/api/v1/enrollments", json={
            "course_id": course["id"], "student_id": student_id,
        }, headers=lecturer_headers)
        assert row.status_code == 201
        enrollment = "/api/v1/enrollments/" + row.json()["id"]

        response = student.get(path)
        assert response.json()["state"] == "unprovisioned"
        assert response.headers["Cache-Control"] == "no-store"
        assert student.put(path).status_code == 403
        assert student.put(course_agent_path(other["id"]), headers=student_headers).status_code == 404
        assert student.get(course_agent_path(uuid4())).status_code == 404

        with ThreadPoolExecutor(max_workers=4) as workers:
            responses = list(workers.map(lambda _: student.put(path, headers=student_headers), range(4)))
        assert all(response.status_code == 200 for response in responses)
        agent = responses[0].json()
        assert agent["state"] == "active"
        assert all(response.json() == agent for response in responses)
        assert agent["created_at"].endswith("Z")
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(StudentAgent)) == 1

        assert lecturer.post(enrollment + "/remove", headers=lecturer_headers).status_code == 200
        inactive = student.get(path).json()
        assert inactive["state"] == "inactive"
        assert inactive["agent_id"] is None
        assert student.put(path, headers=student_headers).status_code == 404
        assert lecturer.post(enrollment + "/restore", headers=lecturer_headers).status_code == 200
        assert student.get(path).json() == agent

        assert lecturer.post(f'/api/v1/courses/{course["id"]}/archive', headers=lecturer_headers).status_code == 200
        assert student.get(path).json()["state"] == "inactive"
        assert student.put(path, headers=student_headers).status_code == 404

    with Session(engine) as db:
        saved = db.scalar(select(StudentAgent))
        assert saved.id == agent["agent_id"]
        assert db.get(CourseEnrollment, saved.enrollment_id).student_id == student_id


def test_students_in_the_same_course_get_distinct_agents(store, test_hash):
    settings, engine = store
    with Session(engine) as db:
        db.add(User(email="peer@example.test", display_name="Fictional Peer", role="student", password_hash=test_hash))
        db.commit()

    app = create_app(settings)
    with TestClient(app) as lecturer, TestClient(app) as first, TestClient(app) as peer:
        lecturer_headers = login(lecturer)
        course = create_course(lecturer, lecturer_headers)
        path = course_agent_path(course["id"])
        agent_ids = []
        for client, email in ((first, "student@example.test"), (peer, "peer@example.test")):
            headers = login(client, email)
            student_id = client.get("/api/v1/auth/session").json()["user"]["id"]
            assert client.get(path).status_code == 404
            assert lecturer.post("/api/v1/enrollments", json={
                "course_id": course["id"], "student_id": student_id,
            }, headers=lecturer_headers).status_code == 201
            assert client.get(path).json()["state"] == "unprovisioned"
            response = client.put(path, headers=headers)
            assert response.status_code == 200
            agent_ids.append(response.json()["agent_id"])

        assert agent_ids[0] != agent_ids[1]
        assert first.get(path).json()["agent_id"] == agent_ids[0]
        assert peer.get(path).json()["agent_id"] == agent_ids[1]
