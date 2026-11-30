"""Bounded, text-only extraction worker. Input is a read-only file handle."""

from itertools import islice
import io
import json
from pathlib import PurePosixPath
import re
import sys
from zipfile import ZipFile

from pypdf import PdfReader, apply_configuration

from app.modules.lecturer.material_validation import OFFICE_NAMESPACES, read_xml


MAX_INPUT = 16 * 1024 * 1024
MAX_ITEMS = 48
MAX_CHARS = 72_000
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
REL_NAMESPACES = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "http://purl.oclc.org/ooxml/officeDocument/relationships",
)
DRAWING_NAMESPACES = (
    "http://schemas.openxmlformats.org/drawingml/2006/main",
    "http://purl.oclc.org/ooxml/drawingml/main",
)


def pdf_pages(file):
    with apply_configuration(
        maximum_declared_stream_length=4_000_000,
        zlib_maximum_output_length=4_000_000,
        lzw_maximum_output_length=4_000_000,
        brotli_maximum_output_length=4_000_000,
        run_length_maximum_output_length=4_000_000,
        stream_decoding_work_maximum_length=16_000_000,
        stream_parsing_work_maximum_count=160_000,
        page_tree_maximum_page_entries=5000,
        xform_maximum_invocations_per_extraction=80,
        jbig2dec_binary=None,
    ):
        reader = PdfReader(file, strict=True, xref_stream_maximum_entries=50_000)
        if reader.is_encrypted:
            raise ValueError("Encrypted documents are not indexed.")
        for number, page in enumerate(islice(reader.pages, MAX_ITEMS + 1), 1):
            yield f"Page {number}", page.extract_text() if number <= MAX_ITEMS else ""


def office_parts(file, kind):
    with ZipFile(file) as archive:
        entries = archive.infolist()
        if len(entries) > 2000 or sum(item.file_size for item in entries) > 100 * 1024 * 1024:
            raise ValueError("Document exceeds extraction limits.")
        if kind == "docx":
            root = read_xml(archive, "word/document.xml")
            paragraph_tags = {f"{{{ns}}}p" for ns in OFFICE_NAMESPACES[kind]}
            text_tags = {f"{{{ns}}}t" for ns in OFFICE_NAMESPACES[kind]}
            number = 0
            for node in root.iter():
                if node.tag in paragraph_tags:
                    text = "".join(part.text or "" for part in node.iter() if part.tag in text_tags)
                    if text.strip():
                        number += 1
                        yield f"Paragraph {number}", text
            return

        root = read_xml(archive, "ppt/presentation.xml")
        relationships = read_xml(archive, "ppt/_rels/presentation.xml.rels")
        slides = {}
        for rel in relationships.iter(REL):
            target = rel.get("Target", "")
            if (rel.get("TargetMode") != "External" and rel.get("Type", "").endswith("/slide")
                    and re.fullmatch(r"(?:/ppt/)?slides/slide[0-9]+\.xml", target)):
                slides[rel.get("Id")] = "ppt/" + target.removeprefix("/ppt/")
        lists = [root.find(f"{{{ns}}}sldIdLst") for ns in OFFICE_NAMESPACES[kind]]
        slide_list = next((node for node in lists if node is not None), None)
        if slide_list is None:
            return
        tags = {f"{{{ns}}}t" for ns in DRAWING_NAMESPACES}
        for number, node in enumerate(slide_list, 1):
            rid = next((node.get(f"{{{ns}}}id") for ns in REL_NAMESPACES if node.get(f"{{{ns}}}id")), None)
            part = slides.get(rid) if rid else None
            if part:
                data = read_xml(archive, PurePosixPath(part).as_posix())
                yield f"Slide {number}", " ".join(text.text or "" for text in data.iter() if text.tag in tags)


def extract(file, kind):
    source = pdf_pages(file) if kind == "pdf" else office_parts(file, kind)
    passages = []
    remaining = MAX_CHARS
    partial = False
    for index, (location, text) in enumerate(source):
        if index >= MAX_ITEMS or remaining <= 0:
            partial = True
            break
        clean = " ".join(text.split())
        if len(clean) > remaining:
            partial = True
        for start in range(0, min(len(clean), remaining), 700):
            passages.append({"location": location, "text": clean[start:min(start + 820, remaining)]})
        remaining -= len(clean)
    return {"status": "partial" if partial else "ready" if passages else "no_text", "passages": passages}


if __name__ == "__main__":
    incoming = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(incoming) > MAX_INPUT or sys.argv[1] not in {"pdf", "docx", "pptx"}:
        sys.exit(1)
    print(json.dumps(extract(io.BytesIO(incoming), sys.argv[1]), ensure_ascii=True))
