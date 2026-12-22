"""Fictional NET302 demo content: an original subnet-mask lesson and a published mission.

    python -m app.demo_content

Run after `app.seed_development` against a demo database. The lesson is shared with students and
approved for the Personal Agent, so the agent can cite it. Rerunning changes nothing.
"""
from datetime import UTC, datetime, timedelta
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import Headers

from app.core.config import Settings
from app.core.database import build_engine
from app.core.identity import User, utc_now
from app.integrations.student_delivery import deliver_mission
from app.modules.lecturer.course_models import Course, CourseTopic, LearningObjective
from app.modules.lecturer.material_models import LearningMaterial
from app.modules.lecturer.material_storage import LocalMaterialStorage
from app.modules.lecturer.material_validation import MIME_TYPES, validate_upload
from app.modules.lecturer.mission_models import LearningMission, MissionObjective
from app.seed_development import DEMO_COURSE_ID, DEV_EMAIL, OBJECTIVES

TOPIC = "Subnet Masks"
LESSON_TITLE = "Subnet masks: a short lesson"
LESSON_FILENAME = "subnet-masks-lesson.docx"
# Original fictional teaching text. Every value is checked with the ipaddress module in the tests.
LESSON = (
    "Subnet masks: a short lesson. Fictional NET302 handout.",
    "A subnet mask marks which bits of an IPv4 address belong to the network. The network bits are ones and "
    "come first. The host bits are zeros and come last. A valid mask never mixes them, so every octet of a mask "
    "is one of 0, 128, 192, 224, 240, 248, 252, 254 or 255.",
    "Prefix to mask. The prefix length counts the one bits. For /27 the first three octets are full, which is "
    "24 bits, and 3 bits remain for the last octet: 128 + 64 + 32 = 224. So /27 is 255.255.255.224. "
    "In the same way, /26 is 255.255.255.192, /28 is 255.255.255.240 and /20 is 255.255.240.0.",
    "Block size. Subtract the last non-zero mask octet from 256. For 255.255.255.224 the block size is "
    "256 - 224 = 32, so /27 networks start at .0, .32, .64, .96 and so on.",
    "Hosts. A /27 leaves 32 - 27 = 5 host bits, which gives 2 to the power 5 = 32 addresses. The network address "
    "and the broadcast address are reserved, so a /27 has 30 usable host addresses.",
    "Common mistake. Writing /27 as 255.255.255.27 copies the prefix number into the last octet. The prefix "
    "counts bits. It is not an octet value.",
    "Check yourself. What is the mask for /29, and how many usable hosts does it give? "
    "Answer: 255.255.255.248, with 6 usable hosts.",
)
MISSION_TITLE = "Subnet masks mission"
MISSION_DESCRIPTION = "Practise converting prefix lengths to dotted subnet masks."
MISSION_INSTRUCTIONS = (
    f'Read the lesson "{LESSON_TITLE}" in Learn. Then, for /26, /27 and /28, write the dotted subnet mask, '
    "the block size and the number of usable host addresses. Finish with one sentence explaining why "
    "255.255.255.27 is not a valid mask."
)
MISSION_DAYS = 14

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def lesson_docx() -> bytes:
    """The lesson as a small Word document, one paragraph per entry."""
    paragraphs = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{escape(text)}</w:t></w:r></w:p>" for text in LESSON)
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/word/document.xml" ContentType="{DOCX_MIME}"/></Types>'))
        archive.writestr("_rels/.rels", (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/></Relationships>'))
        archive.writestr("word/document.xml", (
            f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{WORD_NS}"><w:body>{paragraphs}'
            "</w:body></w:document>"))
    return output.getvalue()


def seed_demo_content(db: Session, storage, max_upload_bytes: int, *, now: datetime | None = None) -> tuple[bool, bool]:
    """Add the lesson and the published mission once. Returns (lesson added, mission added)."""
    now = now or utc_now()
    course = db.get(Course, DEMO_COURSE_ID)
    lecturer = db.scalar(select(User).where(User.email == DEV_EMAIL))
    if course is None or lecturer is None:
        raise SystemExit("Run `python -m app.seed_development` first to create the fictional NET302 course.")
    topic = db.scalar(select(CourseTopic).where(CourseTopic.course_id == course.id, CourseTopic.title == TOPIC))

    lesson_added = db.scalar(select(LearningMaterial.id).where(
        LearningMaterial.course_id == course.id, LearningMaterial.title == LESSON_TITLE)) is None
    if lesson_added:
        upload = UploadFile(BytesIO(lesson_docx()), filename=LESSON_FILENAME,
                            headers=Headers({"content-type": MIME_TYPES["docx"]}))
        details = validate_upload(upload, max_upload_bytes)
        material = LearningMaterial(
            lecturer_id=lecturer.id, course_id=course.id, topic_id=topic.id if topic else None, title=LESSON_TITLE,
            description="Original fictional lesson for the NET302 demo.", storage_key=storage.put(upload.file),
            original_filename=details.original_filename, file_type=details.file_type, mime_type=details.mime_type,
            size_bytes=details.size_bytes, student_visible=True, agent_use=True,
        )
        db.add(material)

    mission_added = db.scalar(select(LearningMission.id).where(
        LearningMission.course_id == course.id, LearningMission.title == MISSION_TITLE)) is None
    if mission_added:
        mission = LearningMission(
            course_id=course.id, topic_id=topic.id if topic else None, title=MISSION_TITLE,
            description=MISSION_DESCRIPTION, instructions=MISSION_INSTRUCTIONS, status="published",
            published_at=now.replace(tzinfo=None), due_at=(now + timedelta(days=MISSION_DAYS)).replace(tzinfo=None),
        )
        db.add(mission)
        db.flush()
        objective = db.scalar(select(LearningObjective.id).where(
            LearningObjective.course_id == course.id, LearningObjective.text == OBJECTIVES[1]))
        if objective:
            db.add(MissionObjective(mission_id=mission.id, objective_id=objective, course_id=course.id))
        db.flush()
        deliver_mission(db, mission)
    db.commit()
    return lesson_added, mission_added


def main() -> None:
    settings = Settings()
    engine = build_engine(settings.database_url)
    try:
        with Session(engine) as db:
            lesson, mission = seed_demo_content(db, LocalMaterialStorage.from_setting(settings.material_storage_dir),
                                                settings.material_max_upload_bytes, now=datetime.now(UTC))
    finally:
        engine.dispose()
    print(f"Lesson \"{LESSON_TITLE}\": {'added' if lesson else 'already present'}. "
          f"Mission \"{MISSION_TITLE}\": {'published' if mission else 'already present'}.")


if __name__ == "__main__":
    main()
