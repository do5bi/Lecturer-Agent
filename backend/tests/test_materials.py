from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.main import create_app
from app.modules.lecturer.material_models import LearningMaterial, RetiredMaterialFile
from app.modules.lecturer.material_storage import LocalMaterialStorage
from app.modules.lecturer.material_validation import CONTENT_TYPES, MIME_TYPES, OOXML
from test_courses import create_course, login, store, test_hash  # Reuse the migrated database and fictional users.


URL = "/api/v1/materials"


def pdf_bytes(width=200):
    output = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=width, height=200)
    writer.write(output)
    return output.getvalue()


def office_bytes(kind):
    path, mime, root = OOXML[kind]
    namespace = "wordprocessingml" if kind == "docx" else "presentationml"
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("[Content_Types].xml", (
            f'<Types xmlns="{CONTENT_TYPES}"><Override PartName="/{path}" ContentType="{mime}"/></Types>'
        ))
        archive.writestr(path, f'<{root} xmlns="http://schemas.openxmlformats.org/{namespace}/2006/main"/>')
    return output.getvalue()


@pytest.fixture
def materials_app(store, tmp_path):
    settings, engine = store
    storage = tmp_path / "private-materials"
    settings = settings.model_copy(update={"material_storage_dir": storage, "material_max_upload_bytes": 2048})
    return create_app(settings), engine, storage


@pytest.fixture
def library(materials_app):
    app, engine, storage = materials_app
    with TestClient(app) as client:
        csrf = login(client)
        course = create_course(client, csrf)
        yield client, csrf, course, engine, storage


def make_topic(client, csrf, course, title="Subnet practice"):
    response = client.post(f"/api/v1/courses/{course['id']}/topics", headers=csrf, json={"title": title, "week": 2})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def upload(client, csrf, course, *, title="Subnet worksheet", topic="", file=None):
    data = {"title": title, "description": "Fictional exercise", "course_id": course["id"], "topic_id": topic}
    return client.post(URL, headers=csrf, data=data, files={"file": file or ("worksheet.pdf", pdf_bytes(), "application/pdf")})


def test_upload_list_filters_and_secure_pdf(library):
    client, csrf, course, _, storage = library
    topic = make_topic(client, csrf, course)
    result = upload(client, csrf, course, topic=topic, file=("../practice.pdf", pdf_bytes(), "application/pdf"))
    assert result.status_code == 201, result.text
    item = result.json()
    assert (item["course_code"], item["topic_id"], item["topic_week"]) == ("NET310", topic, 2)
    assert item["original_filename"] == "practice.pdf"
    assert item["uploaded_at"].endswith("Z")
    assert "storage_key" not in item and len(list(storage.iterdir())) == 1
    params = {"q": "worksheet", "course_id": course["id"], "topic_id": topic, "file_type": "pdf"}
    assert client.get(URL, params=params).json() == [item]
    assert client.get(URL, params=params | {"file_type": "docx"}).json() == []
    assert client.get(URL, params=params | {"q": "%"}).json() == []
    path = f"{URL}/{item['id']}/file"
    download = client.get(path)
    assert download.status_code == 200 and download.content == pdf_bytes()
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.headers["cache-control"] == "no-store"
    assert download.headers["x-content-type-options"] == "nosniff"
    preview = client.get(path, params={"preview": "true"})
    assert preview.status_code == 200 and preview.content == download.content
    assert preview.headers["content-disposition"].startswith("inline;")
    assert preview.headers["cross-origin-resource-policy"] == "same-origin"


@pytest.mark.parametrize("kind", ["docx", "pptx"])
def test_valid_office_files_are_download_only(library, kind):
    client, csrf, course, _, _ = library
    content = office_bytes(kind)
    result = upload(client, csrf, course, file=(f"worksheet.{kind}", content, "application/octet-stream"))
    assert result.status_code == 201, result.text
    path = f"{URL}/{result.json()['id']}/file"
    download = client.get(path)
    assert download.content == content and download.headers["content-type"] == MIME_TYPES[kind]
    assert client.get(path, params={"preview": "true"}).status_code == 415


@pytest.mark.parametrize("file,status", [
    (("notes.txt", b"notes", "text/plain"), 415),
    (("notes.pdf", pdf_bytes(), "text/html"), 415),
    (("notes.pdf", b"%PDF-not a PDF", "application/pdf"), 415),
    (("notes.pptx", office_bytes("docx"), MIME_TYPES["pptx"]), 415),
    (("notes.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 200, MIME_TYPES["doc"]), 415),
    (("notes.ppt", b"not a ppt", MIME_TYPES["ppt"]), 415),
    (("large.pdf", b"x" * 2049, "application/pdf"), 413),
    (("empty.pdf", b"", "application/pdf"), 422),
])
def test_rejects_bad_file_without_writing(library, file, status):
    client, csrf, course, _, storage = library
    assert upload(client, csrf, course, file=file).status_code == status
    assert not storage.exists()


def test_missing_fields_and_body_budget(library):
    client, csrf, course, _, storage = library
    assert upload(client, csrf, course, title=" ").status_code == 422
    file = {"file": ("notes.pdf", pdf_bytes(), "application/pdf")}
    assert client.post(URL, headers=csrf, files=file, data={"title": "Missing course"}).status_code == 422
    form = {"title": (None, "Missing file"), "course_id": (None, course["id"])}
    assert client.post(URL, headers=csrf, files=form).status_code == 422
    headers = csrf | {"Content-Type": "multipart/form-data; boundary=upload-boundary"}
    content = b"--upload-boundary\r\nContent-Disposition: form-data; name=\"file\"; filename=\"large.pdf\"\r\n\r\n"
    assert client.post(URL, headers=headers, content=iter([content, b"x" * 70_000])).status_code == 413
    assert not storage.exists()


def test_course_topic_ownership_and_role(materials_app):
    app, _, _ = materials_app
    with TestClient(app) as first, TestClient(app) as second, TestClient(app) as other:
        csrf, second_csrf = login(first), login(second, "second@example.test")
        course = create_course(first, csrf)
        own_other = create_course(first, csrf, code="NET311")
        foreign = create_course(second, second_csrf)
        foreign_topic = make_topic(second, second_csrf, foreign)
        mismatched = make_topic(first, csrf, own_other)
        assert upload(first, csrf, foreign).status_code == 404
        assert upload(first, csrf, course, topic=foreign_topic).status_code == 404
        assert upload(first, csrf, course, topic=mismatched).status_code == 404
        item = upload(first, csrf, course).json()
        path = f"{URL}/{item['id']}"
        assert other.get(path + "/file").status_code == 401
        assert other.get(URL).status_code == 401
        login(other, "student@example.test")
        assert other.get(path + "/file").status_code == 403
        assert second.get(URL).json() == []
        assert second.get(URL, params={"course_id": course["id"]}).status_code == 404
        assert second.get(path).status_code == 404
        assert second.get(path + "/file", params={"preview": "true"}).status_code == 404
        assert second.put(path, headers=second_csrf, files={"title": (None, "Foreign"), "course_id": (None, foreign["id"])}).status_code == 404
        assert second.delete(path, headers=second_csrf).status_code == 404
        assert first.delete(path).status_code == 403


def test_edit_replace_delete_and_remove_old_file(library):
    client, csrf, course, engine, storage = library
    destination = create_course(client, csrf, code="NET312")
    topic = make_topic(client, csrf, destination)
    item = upload(client, csrf, course).json()
    path = f"{URL}/{item['id']}"
    old_file, = storage.iterdir()
    fields = {"title": (None, "Worked example"), "description": (None, "A fictional subnet"),
              "course_id": (None, destination["id"]), "topic_id": (None, topic)}
    edit = client.put(path, headers=csrf, files=fields)
    assert edit.status_code == 200
    edited = edit.json()
    assert edited["title"] == "Worked example" and edited["description"] == "A fictional subnet"
    assert edited["topic_id"] == topic and edited["course_id"] == destination["id"]
    assert edited["uploaded_at"] == item["uploaded_at"] and old_file.is_file()
    bad = {"file": ("bad.pdf", b"wrong", "application/pdf")}
    assert client.put(path, headers=csrf, files=fields | bad).status_code == 415
    assert client.get(path + "/file").content == pdf_bytes()
    new_body = pdf_bytes(width=250)
    good = {"file": ("updated.pdf", new_body, "application/pdf")}
    result = client.put(path, headers=csrf, files=fields | good)
    assert result.status_code == 200 and result.json()["original_filename"] == "updated.pdf"
    assert not old_file.exists() and len(list(storage.iterdir())) == 1
    assert client.get(path + "/file").content == new_body
    assert client.delete(path, headers=csrf).status_code == 204
    assert client.get(path + "/file").status_code == 404
    assert not list(storage.iterdir())
    with Session(engine) as db:
        assert db.scalars(select(RetiredMaterialFile)).all() == []


def test_database_rejects_topic_course_mismatch(library):
    client, csrf, course, engine, _ = library
    different = create_course(client, csrf, code="NET320")
    topic = make_topic(client, csrf, different)
    with Session(engine) as db:
        material = db.get(LearningMaterial, upload(client, csrf, course).json()["id"])
        material.topic_id = topic
        with pytest.raises(IntegrityError):
            db.commit()


def test_deletion_retries_a_temporarily_locked_file(library, monkeypatch):
    client, csrf, course, engine, storage = library
    item = upload(client, csrf, course).json()
    path = f"{URL}/{item['id']}"
    old, = storage.iterdir()

    def temporarily_locked(*_args):
        raise PermissionError("temporary test lock")

    with monkeypatch.context() as patch:
        patch.setattr(LocalMaterialStorage, "remove", temporarily_locked)
        assert client.delete(path, headers=csrf).status_code == 204
        assert client.get(path + "/file").status_code == 404
        assert old.is_file()
    with Session(engine) as db:
        assert db.get(RetiredMaterialFile, old.name) is not None
    assert upload(client, csrf, course).status_code == 201
    assert not old.exists()


def test_storage_refuses_paths_and_symlinks_outside_root(tmp_path):
    storage = LocalMaterialStorage.from_setting(tmp_path / "materials")
    with pytest.raises(ValueError):
        storage.path("../private.pdf")
    with pytest.raises(ValueError):
        LocalMaterialStorage.from_setting(Path("frontend/public"))


def test_agent_use_is_a_separate_approval_that_a_new_file_or_course_resets(library):
    client, csrf, course, _, _ = library
    item = upload(client, csrf, course).json()
    assert (item["student_visible"], item["agent_use"]) == (False, False)  # Both off by default.
    path = f"{URL}/{item['id']}"
    fields = {"title": (None, item["title"]), "course_id": (None, course["id"])}

    shared = client.put(path, headers=csrf, files=fields | {"student_visible": (None, "true")}).json()
    assert (shared["student_visible"], shared["agent_use"]) == (True, False)  # Sharing alone is not agent use.
    approved = client.put(path, headers=csrf, files=fields | {"agent_use": (None, "true")}).json()
    assert (approved["student_visible"], approved["agent_use"]) == (True, True)
    assert client.get(path, headers=csrf).json()["agent_use"] is True

    replaced = client.put(path, headers=csrf, files=fields | {"file": ("v2.pdf", pdf_bytes(), "application/pdf")})
    assert replaced.status_code == 200 and (replaced.json()["student_visible"], replaced.json()["agent_use"]) == (False, False)

    client.put(path, headers=csrf, files=fields | {"student_visible": (None, "true"), "agent_use": (None, "true")})
    other = create_course(client, csrf, code="NET313")
    moved = client.put(path, headers=csrf, files={"title": (None, item["title"]), "course_id": (None, other["id"])})
    assert moved.status_code == 200 and moved.json()["agent_use"] is False
