"""The lecturer sees each student's mission status, never the submission text. Fictional NET302 data only."""
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.seed_development import DEMO_COURSE_ID, DEV_EMAIL, seed
from test_courses import PASSWORD, login, store, test_hash  # noqa: F401  (pytest fixtures)

MAYA = "maya.chen@example.test"
STUDENT = f"/api/v1/student/courses/{DEMO_COURSE_ID}/missions"


def test_mission_progress_shows_status_per_student_without_submission_text(store, monkeypatch, test_hash):
    settings, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    with Session(engine) as db:
        seed(db)
        db.execute(update(User).where(User.email == MAYA).values(password_hash=test_hash))
        db.commit()
    app = create_app(settings)
    with TestClient(app) as lecturer, TestClient(app) as student, TestClient(app) as other:
        headers = login(lecturer, DEV_EMAIL)
        mission = lecturer.post("/api/v1/missions", headers=headers, json={
            "title": "Subnet masks mission", "instructions": "Convert /26, /27 and /28 to dotted masks.",
            "course_id": DEMO_COURSE_ID, "due_at": (datetime.now(UTC) + timedelta(days=7)).isoformat(),
        }).json()
        progress = f"/api/v1/missions/{mission['id']}/progress"
        assert lecturer.get(progress).json() == {
            "counts": {"assigned": 0, "in_progress": 0, "completed": 0, "cancelled": 0}, "students": []}  # Draft.
        assert lecturer.post(f"/api/v1/missions/{mission['id']}/publish", headers=headers).status_code == 200

        body = lecturer.get(progress).json()
        assert body["counts"] == {"assigned": 3, "in_progress": 0, "completed": 0, "cancelled": 0}
        assert [row["student"] for row in body["students"]] == ["Idris Rahman", "Maya Chen", "Sofia Reyes"]

        student_headers = login(student, MAYA)
        [assigned] = student.get(STUDENT).json()
        path = f"{STUDENT}/{assigned['id']}"
        assert student.post(path + "/start", headers=student_headers).status_code == 200
        assert lecturer.get(progress).json()["counts"]["in_progress"] == 1
        done = student.post(path + "/submit", headers=student_headers, json={"response": "PRIVATE-ANSWER-7f3a"})
        assert done.status_code == 200

        response = lecturer.get(progress)
        assert response.json()["counts"] == {"assigned": 2, "in_progress": 0, "completed": 1, "cancelled": 0}
        maya = next(row for row in response.json()["students"] if row["student"] == "Maya Chen")
        assert maya["status"] == "completed" and maya["updated_at"].endswith("Z")
        assert "PRIVATE-ANSWER" not in response.text

        # Only the owning lecturer: a student is refused and an unknown mission is 404.
        assert student.get(progress).status_code == 403
        assert lecturer.get("/api/v1/missions/00000000-0000-4000-8000-000000000000/progress").status_code == 404
        assert other.get(progress).status_code == 401
