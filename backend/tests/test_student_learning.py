from datetime import UTC, datetime, timedelta
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.identity import User
from app.main import create_app
from app.modules.lecturer.course_models import Course, CourseTopic
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.lecturer.policy_schemas import Activity, Assistance
from app.modules.lecturer.policy_service import PROTECTED, get_effective_policy
from app.modules.student.agent_context import resolve_activity
from app.seed_development import DEMO_COURSE_ID
from test_courses import create_course, login, store, test_hash
from test_materials import make_topic, pdf_bytes


def enrollment(client, csrf, course, student):
    response = client.post("/api/v1/enrollments", headers=csrf, json={"course_id": course, "student_id": student})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_course_material_and_mission_lifecycle(store, test_hash, tmp_path):
    settings, engine = store
    app = create_app(settings.model_copy(update={"material_storage_dir": tmp_path / "materials"}))
    with Session(engine) as db:
        student_id = db.scalar(select(User.id).where(User.email == "student@example.test"))
        second = User(email="peer@example.test", display_name="Fictional Peer", role="student", password_hash=test_hash)
        db.add(second)
        db.commit()
        second_id = second.id
    with TestClient(app) as lecturer, TestClient(app) as first, TestClient(app) as peer:
        lecturer_csrf = login(lecturer)
        student_csrf = login(first, "student@example.test")
        login(peer, "peer@example.test")
        course = create_course(lecturer, lecturer_csrf)
        topic = make_topic(lecturer, lecturer_csrf, course)
        course_id = course["id"]
        own = enrollment(lecturer, lecturer_csrf, course_id, student_id)
        base = f"/api/v1/student/courses/{course_id}"
        assert lecturer.get(base).status_code == 403
        assert first.get("/api/v1/courses").status_code == 403
        assert peer.get(base).status_code == 404
        assert first.get(base).json()["topics"][0]["id"] == topic

        fields = {"title": "Subnetting resource", "course_id": course_id, "topic_id": topic}
        uploaded = lecturer.post("/api/v1/materials", headers=lecturer_csrf, data=fields,
                                 files={"file": ("subnet.pdf", pdf_bytes(), "application/pdf")})
        assert uploaded.status_code == 201, uploaded.text
        material_id = uploaded.json()["id"]
        file = f"{base}/materials/{material_id}/file"
        assert first.get(file).status_code == 404
        publish = lecturer.put(f"/api/v1/materials/{material_id}", headers=lecturer_csrf,
                               files={key: (None, value) for key, value in (fields | {"student_visible": "true"}).items()})
        assert publish.status_code == 200, publish.text
        preview = first.get(file, params={"preview": "true"})
        assert preview.content == pdf_bytes()
        assert preview.headers["content-disposition"].startswith("inline;")
        assert preview.headers["cache-control"] == "no-store"
        assert peer.get(file).status_code == 404
        assert first.get(f"/api/v1/materials/{material_id}/file").status_code == 403

        data = {"title": "Fictional subnet mission", "instructions": "Original instructions.", "course_id": course_id,
                "topic_id": topic, "due_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()}
        draft = lecturer.post("/api/v1/missions", headers=lecturer_csrf, json=data).json()
        lecturer_path = "/api/v1/missions/" + draft["id"]
        assert first.get(base + "/missions").json() == []
        assert lecturer.post(lecturer_path + "/publish", headers=lecturer_csrf).status_code == 200
        [assigned] = first.get(base + "/missions").json()
        own_mission = base + "/missions/" + assigned["id"]
        assert assigned["id"] != draft["id"]
        assert first.get(own_mission).json()["materials"][0]["id"] == material_id
        edited = lecturer.put(lecturer_path, headers=lecturer_csrf, json=data | {"instructions": "Revised instructions."})
        assert edited.status_code == 200, edited.text
        assert first.get(own_mission).json()["instructions"] == "Original instructions."
        enrollment(lecturer, lecturer_csrf, course_id, second_id)
        assert peer.get(own_mission).status_code == 404
        [peer_assignment] = peer.get(base + "/missions").json()
        assert peer_assignment["instructions"] == "Revised instructions."

        assert first.post(own_mission + "/start").status_code == 403
        assert first.post(own_mission + "/submit", headers=student_csrf, json={"response": "Work"}).status_code == 409
        assert first.post(own_mission + "/start", headers=student_csrf).json()["state"] == "in_progress"
        assert first.post(own_mission + "/submit", headers=student_csrf, json={"response": " "}).status_code == 422
        submission = first.post(own_mission + "/submit", headers=student_csrf, json={"response": "My private work."})
        assert submission.status_code == 200, submission.text
        assert submission.json()["state"] == "completed"
        assert first.post(own_mission + "/submit", headers=student_csrf,
                          json={"response": "My private work."}).json() == submission.json()
        assert "submission" not in lecturer.get(lecturer_path).json()
        dashboard = first.get("/api/v1/student/dashboard").json()
        assert dashboard["completed"] == 1 and dashboard["pending"] == 0
        assert lecturer.post(lecturer_path + "/archive", headers=lecturer_csrf).status_code == 200
        cancelled = peer.get(base + "/missions/" + peer_assignment["id"]).json()
        assert cancelled["state"] == "cancelled" and cancelled["cancelled_at"].endswith("Z")
        assert first.get(own_mission).json()["state"] == "completed"
        assert lecturer.post(f"/api/v1/enrollments/{own}/remove", headers=lecturer_csrf).status_code == 200
        assert first.get(own_mission).status_code == first.get(file).status_code == 404
        assert lecturer.post(f"/api/v1/enrollments/{own}/restore", headers=lecturer_csrf).status_code == 200
        assert first.get(own_mission).json()["submission"] == "My private work."
        assert lecturer.post(f"/api/v1/courses/{course_id}/archive", headers=lecturer_csrf).status_code == 200
        assert first.get(base).status_code == first.get(file).status_code == 404


def test_demo_practice_and_trusted_lecture_context(store):
    settings, engine = store
    with Session(engine) as db:
        owner = db.scalar(select(User.id).where(User.email == "first@example.test"))
        student = db.scalar(select(User.id).where(User.email == "student@example.test"))
        course = Course(id=DEMO_COURSE_ID, lecturer_id=owner, name="Demo course", code="NET302",
                        semester="Semester 1", academic_year="2026/2027")
        db.add(course)
        db.flush()
        member = CourseEnrollment(course_id=course.id, student_id=student)
        topic = CourseTopic(course_id=course.id, title="Subnetting", week=1, content="Fictional topic")
        db.add_all([member, topic])
        db.commit()
        assert resolve_activity(db, member, None) is None
        assert resolve_activity(db, member, str(uuid4())) is None
        assert resolve_activity(db, member, topic.id).activity == Activity.LECTURE_REVISION
        assert all(get_effective_policy(db, course, item).effective.level == Assistance.DISABLED for item in PROTECTED)
        topic.archived_at = datetime.now(UTC).replace(tzinfo=None)
        db.flush()
        assert resolve_activity(db, member, topic.id) is None
    with TestClient(create_app(settings)) as client:
        csrf = login(client, "student@example.test")
        practice = f"/api/v1/student/courses/{DEMO_COURSE_ID}/practice"
        quiz = client.get(practice).json()[0]
        assert quiz["provenance"] == "demo" and "correct" not in quiz["questions"][0]
        submit = f"{practice}/{quiz['id']}/attempts"
        body = {"attempt_id": str(uuid4()), "answers": {"network": 1, "broadcast": 0, "hosts": 2}}
        assert client.post(submit, json=body).status_code == 403
        answer = client.post(submit, headers=csrf, json=body)
        assert answer.status_code == 200, answer.text
        assert answer.json()["score"] == 2
        assert answer.json()["feedback"][1]["correct"] == 3
        assert client.post(submit, headers=csrf, json=body).json() == answer.json()
        assert client.get(practice + "/attempts").json() == [answer.json()]
        assert client.post(submit, headers=csrf, json=body | {"answers": {"network": 0}}).status_code == 409
        assert client.post(submit, headers=csrf, json={"attempt_id": str(uuid4()), "answers": {"network": 0}}).status_code == 422


def test_upgrade_backfills_existing_assignment_and_preserves_lecturer_data(store):
    settings, engine = store
    config = Config("alembic.ini")
    command.downgrade(config, "0009_lecturer_workspace")
    with engine.begin() as db:
        owner = db.scalar(select(User.id).where(User.email == "first@example.test"))
        student = db.scalar(select(User.id).where(User.email == "student@example.test"))
        course_id, mission_id, member_id = (str(uuid4()) for _ in range(3))
        db.execute(text("""INSERT INTO courses (id, lecturer_id, code, name, description, semester, academic_year, status, created_at, updated_at)
                           VALUES (:id, :owner, 'TEST', 'Fictional course', '', 'Summer', '2026/2027', 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""),
                   {"id": course_id, "owner": owner})
        db.execute(text("""INSERT INTO course_enrollments (id, student_id, course_id, status, enrolled_at, updated_at)
                           VALUES (:id, :student, :course, 'active', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""),
                   {"id": member_id, "student": student, "course": course_id})
        db.execute(text("""INSERT INTO learning_missions (id, course_id, title, description, instructions, due_at, published_at, status, created_at, updated_at)
                           VALUES (:id, :course, 'Fictional mission', '', 'Original assignment.', '2099-01-01 00:00:00', CURRENT_TIMESTAMP, 'published', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"""),
                   {"id": mission_id, "course": course_id})
    command.upgrade(config, "head")
    with TestClient(create_app(settings)) as client:
        login(client, "student@example.test")
        [item] = client.get(f"/api/v1/student/courses/{course_id}/missions").json()
        assert item["instructions"] == "Original assignment." and item["state"] == "assigned"
    with engine.connect() as db:
        assert db.execute(text("PRAGMA foreign_key_check")).all() == []
        assert db.scalar(text("PRAGMA integrity_check")) == "ok"
