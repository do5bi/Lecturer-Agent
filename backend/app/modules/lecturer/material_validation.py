from dataclasses import dataclass
from pathlib import PurePosixPath
import re
import struct
from unicodedata import category
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

import olefile
from fastapi import HTTPException
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from starlette.datastructures import UploadFile


MIME_TYPES = {
    "pdf": "application/pdf",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
MIME_ALIASES = {
    "pdf": {"application/x-pdf"},
    "ppt": {"application/mspowerpoint", "application/x-mspowerpoint"},
    "doc": {"application/vnd.ms-word"},
}
OOXML = {
    "docx": ("word/document.xml", "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml", "document"),
    "pptx": ("ppt/presentation.xml", "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml", "presentation"),
}
OFFICE_NAMESPACES = {
    "docx": {"http://schemas.openxmlformats.org/wordprocessingml/2006/main", "http://purl.oclc.org/ooxml/wordprocessingml/main"},
    "pptx": {"http://schemas.openxmlformats.org/presentationml/2006/main", "http://purl.oclc.org/ooxml/presentationml/main"},
}
CONTENT_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_LIMIT = 8 * 1024 * 1024


@dataclass(frozen=True)
class FileDetails:
    original_filename: str
    file_type: str
    mime_type: str
    size_bytes: int


def safe_filename(filename: str) -> str:
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if not category(char).startswith("C"))
    name = re.sub(r'[<>:"|?*]', "_", name).strip(" .")
    stem, dot, extension = name.rpartition(".")
    if not dot or not stem.strip(" .") or extension.lower() not in MIME_TYPES:
        raise HTTPException(415, "Choose a PDF, PPT, PPTX, DOC, or DOCX file.")
    return f"{stem[:174].rstrip(' .')}.{extension}"


def validate_pdf(file) -> None:
    if file.read(5) != b"%PDF-":
        raise ValueError
    file.seek(0)
    pdf = PdfReader(file, strict=True)
    if pdf.is_encrypted or not pdf.pages:
        raise ValueError
    # The browser previews the original PDF. Reject common active document features.
    root = pdf.root_object
    names = root.get("/Names")
    if any(key in root for key in ("/OpenAction", "/AA", "/AcroForm")) or (
        names and any(key in names.get_object() for key in ("/JavaScript", "/EmbeddedFiles"))
    ):
        raise ValueError
    for page in pdf.pages:
        if "/AA" in page:
            raise ValueError
        annotations = page.get("/Annots")
        if not annotations:
            continue
        for reference in annotations.get_object():
            annotation = reference.get_object()
            action = annotation.get("/A")
            if "/AA" in annotation or annotation.get("/Subtype") in {"/FileAttachment", "/RichMedia", "/Screen", "/Movie", "/Sound"}:
                raise ValueError
            if action and (action.get_object().get("/S") not in {"/GoTo", "/URI"} or "/Next" in action.get_object()):
                raise ValueError
            if action and action.get_object().get("/S") == "/URI":
                if not str(action.get_object().get("/URI", "")).lower().startswith(("https://", "http://", "mailto:")):
                    raise ValueError


def read_xml(archive: ZipFile, name: str):
    if archive.getinfo(name).file_size > XML_LIMIT:
        raise ValueError
    content = archive.read(name)
    if b"<!DOCTYPE" in content.replace(b"\0", b"").upper():
        raise ValueError
    return ElementTree.fromstring(content)


def validate_ooxml(file, kind: str) -> None:
    if file.read(4) != b"PK\x03\x04":
        raise ValueError
    file.seek(0)
    part, mime, element = OOXML[kind]
    with ZipFile(file) as archive:
        entries = archive.infolist()
        if len(entries) > 2000 or sum(item.file_size for item in entries) > 100 * 1024 * 1024:
            raise ValueError
        names = {item.filename for item in entries}
        if len(names) != len(entries) or any(
            item.flag_bits & 1 or "\\" in item.filename or item.filename.startswith("/")
            or ".." in PurePosixPath(item.filename).parts or ":" in item.filename
            or item.filename.lower().endswith("/vbaproject.bin")
            for item in entries
        ):
            raise ValueError
        types = read_xml(archive, "[Content_Types].xml")
        if types.tag != f"{{{CONTENT_TYPES}}}Types" or not any(
            node.get("PartName") == "/" + part and node.get("ContentType") == mime
            for node in types.findall(f"{{{CONTENT_TYPES}}}Override")
        ):
            raise ValueError
        if read_xml(archive, part).tag not in {f"{{{namespace}}}{element}" for namespace in OFFICE_NAMESPACES[kind]}:
            raise ValueError
        if archive.testzip() is not None:
            raise ValueError


def validate_legacy(file, kind: str) -> None:
    if file.read(8) != olefile.MAGIC:
        raise ValueError
    file.seek(0)
    with olefile.OleFileIO(file, raise_defects=olefile.DEFECT_INCORRECT) as office:
        if kind == "doc":
            header = office.openstream("WordDocument").read(32)
            if len(header) != 32 or header[:2] != b"\xec\xa5":
                raise ValueError
            flags = int.from_bytes(header[10:12], "little")
            if flags & 0x8100 or not office.exists("1Table" if flags & 0x0200 else "0Table"):
                raise ValueError
        else:
            current = office.openstream("Current User").read(20)
            if len(current) != 20 or current[12:16] != b"\x5f\xc0\x91\xe3":
                raise ValueError
            with office.openstream("PowerPoint Document") as document:
                document.seek(int.from_bytes(current[16:20], "little"))
                _, record_type, record_length = struct.unpack("<HHI", document.read(8))
                if record_type != 4085 or record_length < 28 or len(document.read(28)) != 28:
                    raise ValueError


def validate_upload(upload: UploadFile, max_bytes: int) -> FileDetails:
    name = safe_filename(upload.filename or "")
    kind = name.rsplit(".", 1)[1].lower()
    mime = MIME_TYPES[kind]
    declared_mime = (upload.content_type or "").split(";", 1)[0].strip().lower()
    # Generic declarations are common for Office files. The byte checks still apply.
    if declared_mime not in {"", "application/octet-stream", mime, *MIME_ALIASES.get(kind, ())}:
        raise HTTPException(415, "The supplied file type does not match the filename.")
    size = upload.file.seek(0, 2)
    upload.file.seek(0)
    if not size:
        raise HTTPException(422, "Choose a file that is not empty.")
    if size > max_bytes:
        raise HTTPException(413, f"The file exceeds the {max_bytes / (1024 * 1024):g} MB upload limit.")
    try:
        if kind == "pdf":
            validate_pdf(upload.file)
        elif kind in OOXML:
            validate_ooxml(upload.file, kind)
        else:
            validate_legacy(upload.file, kind)
    except (ValueError, TypeError, AttributeError, OSError, KeyError, IndexError, RuntimeError, struct.error,
            ElementTree.ParseError, BadZipFile, PyPdfError) as exc:
        raise HTTPException(415, "The file is damaged, protected, or does not match the supported format.") from exc
    finally:
        upload.file.seek(0)
    return FileDetails(name, kind, mime, size)
