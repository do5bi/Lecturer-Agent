"""The demo lesson and mission: correct facts, valid file, delivered once. Fictional data only."""
import ipaddress
import re
from io import BytesIO

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.datastructures import Headers

from app.demo_content import LESSON, LESSON_FILENAME, LESSON_TITLE, MISSION_TITLE, lesson_docx, seed_demo_content
from app.modules.lecturer.material_models import LearningMaterial
from app.modules.lecturer.material_storage import LocalMaterialStorage
from app.modules.lecturer.material_validation import MIME_TYPES, validate_upload
from app.modules.lecturer.mission_models import LearningMission
from app.modules.student.agent_context import material_grants
from app.modules.lecturer.enrollment_models import CourseEnrollment
from app.modules.student.models import Assignment
from app.seed_development import DEMO_COURSE_ID, seed
from test_courses import PASSWORD, store, test_hash  # noqa: F401  (pytest fixtures)

TEXT = " ".join(LESSON)


def mask(prefix: int) -> str:
    return str(ipaddress.ip_network(f"0.0.0.0/{prefix}").netmask)


def test_every_number_in_the_lesson_is_correct():
    pairs = re.findall(r"/(\d+) is (\d+\.\d+\.\d+\.\d+)", TEXT)
    assert len(pairs) == 4  # /27, /26, /28 and /20. The /29 answer is checked below.
    assert all(value == mask(int(prefix)) for prefix, value in pairs)
    network = ipaddress.ip_network("0.0.0.0/27")
    assert f"256 - 224 = {network.num_addresses}" in TEXT
    assert f"{network.num_addresses - 2} usable host addresses" in TEXT
    starts = [str(net.network_address).rsplit(".", 1)[1] for net in ipaddress.ip_network("0.0.0.0/24").subnets(new_prefix=27)]
    assert ".0, .32, .64, .96" == ", ".join("." + start for start in starts[:4])
    slash29 = ipaddress.ip_network("0.0.0.0/29")
    assert f"Answer: {slash29.netmask}, with {slash29.num_addresses - 2} usable hosts." in TEXT
    assert "255.255.255.27" in TEXT and "copies the prefix number" in TEXT  # The misconception is named as wrong.


def test_the_lesson_is_a_valid_docx_upload():
    upload = UploadFile(BytesIO(lesson_docx()), filename=LESSON_FILENAME, headers=Headers({"content-type": MIME_TYPES["docx"]}))
    assert validate_upload(upload, 1024 * 1024).file_type == "docx"


def test_seed_adds_a_shared_agent_approved_lesson_and_a_delivered_mission_once(store, monkeypatch, tmp_path):
    _, engine = store
    monkeypatch.setenv("LECTURER_AGENT_DEV_PASSWORD", PASSWORD)
    storage = LocalMaterialStorage.from_setting(tmp_path / "files")
    with Session(engine) as db:
        seed(db)
        assert seed_demo_content(db, storage, 1024 * 1024) == (True, True)
        assert seed_demo_content(db, storage, 1024 * 1024) == (False, False)  # Rerunning changes nothing.
        lesson = db.scalar(select(LearningMaterial).where(LearningMaterial.title == LESSON_TITLE))
        assert (lesson.student_visible, lesson.agent_use, lesson.file_type) == (True, True, "docx")
        mission = db.scalar(select(LearningMission).where(LearningMission.title == MISSION_TITLE))
        assert mission.status == "published" and mission.due_at > mission.published_at
        assert db.scalar(select(func.count()).select_from(Assignment).where(Assignment.mission_id == mission.id)) == 3
        enrollment = db.scalars(select(CourseEnrollment).where(CourseEnrollment.course_id == DEMO_COURSE_ID)).first()
        assert lesson.id in material_grants(db, enrollment)
