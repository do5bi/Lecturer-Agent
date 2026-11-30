import json
import os
from pathlib import Path
import subprocess
import sys
from threading import BoundedSemaphore

from sqlalchemy import insert, literal, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.modules.lecturer.agent_models import MaterialTextIndex
from app.modules.lecturer.material_models import LearningMaterial
from app.modules.lecturer.material_storage import MaterialStorage


MAX_INDEX_BYTES = 16 * 1024 * 1024
EXTRACTION_SLOTS = BoundedSemaphore(2)


def extract_text(storage: MaterialStorage, material: LearningMaterial) -> tuple[str, list]:
    if material.file_type in {"doc", "ppt"}:
        return "legacy", []
    if material.size_bytes > MAX_INDEX_BYTES:
        return "too_large", []
    if not EXTRACTION_SLOTS.acquire(blocking=False):
        return "unavailable", []
    try:
        # Give the worker only the already-authorized file, never a user-supplied path or environment secrets.
        env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "TEMP", "TMP") if key in os.environ}
        with storage.open(material.storage_key) as file:
            output = subprocess.run(
                [sys.executable, "-m", "app.modules.lecturer.document_worker", material.file_type],
                stdin=file, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                cwd=Path(__file__).resolve().parents[3], timeout=4, check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        data = json.loads(output.stdout)
        return data["status"], data["passages"]
    except (OSError, ValueError, subprocess.SubprocessError):
        return "unavailable", []
    finally:
        EXTRACTION_SLOTS.release()


def write_current_index(db: Session, material: LearningMaterial, status: str, passages: list) -> None:
    table = MaterialTextIndex.__table__
    current_version = (LearningMaterial.id == material.id, LearningMaterial.storage_key == material.storage_key)
    columns = ["material_id", "storage_key", "status", "passages"]
    source = select(
        LearningMaterial.id, LearningMaterial.storage_key, literal(status), literal(passages, type_=table.c.passages.type),
    ).where(*current_version)
    if db.get_bind().dialect.name == "sqlite":
        # SQLite serializes writers. Check the current key in the insert itself and let the unique index handle a racing insert.
        db.execute(sqlite_insert(table).from_select(columns, source).on_conflict_do_nothing(index_elements=[table.c.material_id]))
        return

    # On row-locking engines, coordinate with replacement and deletion before checking the index.
    locked_id = db.scalar(select(LearningMaterial.id).where(*current_version).with_for_update())
    if locked_id is not None:
        source = source.where(~select(table.c.material_id).where(table.c.material_id == locked_id).exists())
        db.execute(insert(table).from_select(columns, source))
