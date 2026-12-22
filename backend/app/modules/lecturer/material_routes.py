from collections.abc import AsyncIterator, Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import logging
from typing import Annotated, BinaryIO, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from starlette.background import BackgroundTask
from starlette.datastructures import Headers, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.api.auth import Lecturer, LecturerWrite
from app.core.database import DbSession
from app.core.identity import utc_now
from app.modules.lecturer.course_models import Course, CourseTopic
from app.modules.lecturer.course_routes import editable_course, owned_course
from app.modules.lecturer.agent_models import MaterialTextIndex
from app.modules.lecturer.material_models import LearningMaterial, RetiredMaterialFile
from app.modules.lecturer.material_storage import MaterialStorage
from app.modules.lecturer.material_validation import validate_upload


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/materials", tags=["Lecturer learning materials"], responses={
    401: {"description": "Lecturer session required"},
    403: {"description": "Lecturer role or valid request verification token required"},
    404: {"description": "Material or course unavailable to the lecturer"},
})
FileType = Literal["pdf", "ppt", "pptx", "doc", "docx"]


class MaterialInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    course_id: UUID
    topic_id: UUID | None = None
    student_visible: bool | None = None
    agent_use: bool | None = None


class MaterialView(BaseModel):
    id: UUID
    title: str
    description: str
    course_id: UUID
    course_name: str
    course_code: str
    topic_id: UUID | None
    topic_title: str | None
    topic_week: int | None
    original_filename: str
    file_type: FileType
    mime_type: str
    size_bytes: int
    uploaded_at: datetime
    student_visible: bool
    agent_use: bool


class MaterialLimits(BaseModel):
    max_upload_bytes: int


@dataclass(frozen=True)
class MaterialForm:
    fields: MaterialInput
    file: UploadFile | None


class UploadTooLarge(MultiPartException):
    pass


async def material_form(request: Request, _lecturer: LecturerWrite) -> AsyncIterator[MaterialForm]:
    content_type = request.headers.get("content-type", "")
    if content_type.partition(";")[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "Send the material as multipart form data.")

    max_bytes = request.app.state.settings.material_max_upload_bytes
    limit = max_bytes + 64 * 1024  # Allow bounded multipart headers and metadata.
    too_large = f"The file exceeds the {max_bytes / (1024 * 1024):g} MB upload limit."
    length = request.headers.get("content-length")
    if length is not None and length.isascii() and length.isdecimal() and len(length) > 12:
        raise HTTPException(413, too_large)
    if length is not None:
        if not length.isascii() or not length.isdecimal():
            raise HTTPException(400, "Invalid request size.")
        if int(length) > limit:
            raise HTTPException(413, too_large)

    async def bounded_body() -> AsyncIterator[bytes]:
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > limit:
                raise UploadTooLarge(too_large)
            yield chunk

    parser = MultiPartParser(
        Headers({"content-type": content_type}), bounded_body(), max_files=1, max_fields=6, max_part_size=16 * 1024,
    )
    try:
        form = await parser.parse()
    except UploadTooLarge as exc:
        raise HTTPException(413, too_large) from exc
    except MultiPartException as exc:
        raise HTTPException(400, "The material form could not be read.") from exc
    try:
        values = dict(form)
        upload = values.pop("file", None)
        if upload is not None and not isinstance(upload, UploadFile):
            raise HTTPException(422, "Choose a file to upload.")
        if len(form.multi_items()) != len(form):
            raise HTTPException(422, "Send each material field once.")
        if values.get("topic_id") == "":
            values["topic_id"] = None
        try:
            fields = MaterialInput.model_validate(values)
        except ValidationError as exc:
            raise RequestValidationError([
                {"loc": ("body", *error["loc"]), "msg": error["msg"], "type": error["type"]}
                for error in exc.errors(include_input=False)
            ]) from exc
        yield MaterialForm(fields, upload)
    finally:
        await form.close()


FormData = Annotated[MaterialForm, Depends(material_form)]


def material_request_schema(*, require_file: bool):
    return {"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object",
        "required": ["title", "course_id", *(["file"] if require_file else [])],
        "properties": {
            "title": {"type": "string", "maxLength": 160},
            "description": {"type": "string", "maxLength": 4000},
            "course_id": {"type": "string", "format": "uuid"},
            "topic_id": {"type": "string", "format": "uuid"},
            "student_visible": {"type": "boolean"},
            "agent_use": {"type": "boolean"},
            "file": {"type": "string", "format": "binary"},
        },
    }}}}}


def material_scope(lecturer_id: str):
    return (
        select(LearningMaterial, Course, CourseTopic)
        .join(Course, LearningMaterial.course_id == Course.id)
        .outerjoin(CourseTopic, LearningMaterial.topic_id == CourseTopic.id)
        .where(LearningMaterial.lecturer_id == lecturer_id, Course.lecturer_id == lecturer_id)
    )


def get_owned(db: Session, lecturer_id: str, material_id: UUID) -> tuple[LearningMaterial, Course, CourseTopic | None]:
    row = db.execute(material_scope(lecturer_id).where(LearningMaterial.id == str(material_id))).one_or_none()
    if row is None:
        raise HTTPException(404, "Learning material not found.")
    return tuple(row)


def as_view(material: LearningMaterial, course: Course, topic: CourseTopic | None) -> MaterialView:
    return MaterialView(
        id=material.id, title=material.title, description=material.description,
        course_id=course.id, course_name=course.name, course_code=course.code,
        topic_id=topic.id if topic else None, topic_title=topic.title if topic else None,
        topic_week=topic.week if topic else None, original_filename=material.original_filename,
        file_type=material.file_type, mime_type=material.mime_type, size_bytes=material.size_bytes,
        uploaded_at=material.uploaded_at.replace(tzinfo=UTC),
        student_visible=material.student_visible, agent_use=material.agent_use,
    )


def linked_topic(db: Session, course: Course, topic_id: UUID | None, current_topic: str | None) -> CourseTopic | None:
    if topic_id is None:
        return None
    topic = db.get(CourseTopic, str(topic_id))
    if topic is None or topic.course_id != course.id:
        raise HTTPException(404, "Weekly topic not found in the selected course.")
    if topic.archived_at is not None and topic.id != current_topic:
        raise HTTPException(409, "Restore the weekly topic before assigning new materials to it.")
    return topic


def remove_retired_files(db: Session, storage: MaterialStorage) -> None:
    try:
        for key in db.scalars(select(RetiredMaterialFile.storage_key).limit(25)).all():
            try:
                storage.remove(key)
            except (OSError, ValueError):
                logger.warning("Could not remove a retired learning material file. A later mutation will retry.")
                continue
            db.execute(delete(RetiredMaterialFile).where(RetiredMaterialFile.storage_key == key))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.warning("Could not record learning material file cleanup. A later mutation will retry.")


def save_material(
    db: Session, request: Request, lecturer_id: str, form: MaterialForm, material: LearningMaterial | None = None,
) -> MaterialView:
    fields = form.fields
    storage = request.app.state.material_storage
    details = validate_upload(form.file, request.app.state.settings.material_max_upload_bytes) if form.file else None
    course = editable_course(db, fields.course_id, lecturer_id)
    topic = linked_topic(db, course, fields.topic_id, material.topic_id if material else None)
    if material is None:
        material = LearningMaterial(lecturer_id=lecturer_id)
    if fields.student_visible is not None:
        material.student_visible = fields.student_visible
    elif material.course_id != course.id or form.file is not None:
        material.student_visible = False
    # Agent use needs its own approval, and a new file or course needs it again.
    if fields.agent_use is not None:
        material.agent_use = fields.agent_use
    elif material.course_id != course.id or form.file is not None:
        material.agent_use = False
    material.title = fields.title
    material.description = fields.description
    material.course_id = course.id
    material.topic_id = topic.id if topic else None

    new_key = None
    previous_key = None
    try:
        if form.file is not None and details is not None:
            new_key = storage.put(form.file.file)
            previous_key = material.storage_key
            if previous_key:
                db.add(RetiredMaterialFile(storage_key=previous_key))
            material.storage_key = new_key
            for field, value in asdict(details).items():
                setattr(material, field, value)
            material.uploaded_at = utc_now()
        db.add(material)
        db.flush()
        if previous_key:
            # Lock/update the material before invalidating its old index in the same transaction.
            db.execute(delete(MaterialTextIndex).where(
                MaterialTextIndex.material_id == material.id, MaterialTextIndex.storage_key == previous_key,
            ))
        view = as_view(material, course, topic)
        db.commit()
    except Exception as exc:
        db.rollback()
        if new_key is not None:
            try:
                storage.remove(new_key)
            except (OSError, ValueError):
                db.add(RetiredMaterialFile(storage_key=new_key))
                db.commit()
        if isinstance(exc, (IntegrityError, StaleDataError)):
            raise HTTPException(409, "The material changed. Reload the library and try again.") from exc
        if isinstance(exc, OSError):
            raise HTTPException(503, "Material storage is temporarily unavailable.") from exc
        raise
    remove_retired_files(db, storage)
    return view


@router.get("/limits", response_model=MaterialLimits)
def material_limits(request: Request, _lecturer: Lecturer):
    return MaterialLimits(max_upload_bytes=request.app.state.settings.material_max_upload_bytes)


@router.get("", response_model=list[MaterialView])
def list_materials(
    db: DbSession, lecturer: Lecturer, course_id: UUID | None = None, topic_id: UUID | None = None,
    file_type: FileType | None = None, q: Annotated[str | None, Query(max_length=120)] = None,
):
    lecturer_id = lecturer.user.id
    query = material_scope(lecturer_id)
    if course_id is not None:
        owned_course(db, course_id, lecturer_id)
        query = query.where(LearningMaterial.course_id == str(course_id))
    if topic_id is not None:
        owner = db.scalar(select(CourseTopic.course_id).join(Course).where(
            CourseTopic.id == str(topic_id), Course.lecturer_id == lecturer_id,
        ))
        if owner is None or (course_id is not None and owner != str(course_id)):
            raise HTTPException(404, "Weekly topic not found in the selected course.")
        query = query.where(LearningMaterial.topic_id == str(topic_id))
    if file_type:
        query = query.where(LearningMaterial.file_type == file_type)
    if q and (term := q.strip()):
        query = query.where(LearningMaterial.title.icontains(term, autoescape=True))
    return [as_view(*row) for row in db.execute(query.order_by(LearningMaterial.uploaded_at.desc(), LearningMaterial.id))]


@router.post("", response_model=MaterialView, status_code=201, openapi_extra=material_request_schema(require_file=True))
def upload_material(db: DbSession, request: Request, lecturer: LecturerWrite, form: FormData):
    if form.file is None:
        raise HTTPException(422, "Choose a file to upload.")
    return save_material(db, request, lecturer.user.id, form)


@router.get("/{material_id}", response_model=MaterialView)
def material_detail(db: DbSession, lecturer: Lecturer, material_id: UUID):
    return as_view(*get_owned(db, lecturer.user.id, material_id))


@router.put("/{material_id}", response_model=MaterialView, openapi_extra=material_request_schema(require_file=False))
def update_material(db: DbSession, request: Request, lecturer: LecturerWrite, material_id: UUID, form: FormData):
    material, _, _ = get_owned(db, lecturer.user.id, material_id)
    return save_material(db, request, lecturer.user.id, form, material)


@router.delete("/{material_id}", status_code=204)
def delete_material(db: DbSession, request: Request, lecturer: LecturerWrite, material_id: UUID):
    material, _, _ = get_owned(db, lecturer.user.id, material_id)
    db.add(RetiredMaterialFile(storage_key=material.storage_key))
    db.delete(material)
    try:
        db.commit()
    except (IntegrityError, StaleDataError) as exc:
        db.rollback()
        raise HTTPException(409, "The material changed. Reload the library and try again.") from exc
    remove_retired_files(db, request.app.state.material_storage)
    return Response(status_code=204)


def file_chunks(file: BinaryIO) -> Iterator[bytes]:
    with file:
        while chunk := file.read(128 * 1024):
            yield chunk


@router.get("/{material_id}/file", response_class=StreamingResponse)
def material_file(db: DbSession, request: Request, lecturer: Lecturer, material_id: UUID, preview: bool = False):
    material, _, _ = get_owned(db, lecturer.user.id, material_id)
    return stream_material(request, material, preview)


def stream_material(request: Request, material: LearningMaterial, preview: bool):
    if preview and material.file_type != "pdf":
        raise HTTPException(415, "Preview is only available for PDF files. Download this file to open it.")
    try:
        file = request.app.state.material_storage.open(material.storage_key)
    except FileNotFoundError as exc:
        raise HTTPException(404, "The stored file is unavailable.") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Material storage is temporarily unavailable.") from exc

    disposition = "inline" if preview else "attachment"
    return StreamingResponse(file_chunks(file), media_type=material.mime_type, background=BackgroundTask(file.close), headers={
        "Content-Length": str(material.size_bytes),
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(material.original_filename, safe='')}",
        "X-Content-Type-Options": "nosniff",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Content-Security-Policy": "frame-ancestors 'self'",
        "X-Frame-Options": "SAMEORIGIN",
    })
