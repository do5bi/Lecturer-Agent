from dataclasses import dataclass
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from typing import BinaryIO, Protocol
from uuid import uuid4

from app.core.config import REPOSITORY_ROOT


class MaterialStorage(Protocol):
    def put(self, source: BinaryIO) -> str: ...
    def open(self, key: str) -> BinaryIO: ...
    def remove(self, key: str) -> None: ...


@dataclass(frozen=True)
class LocalMaterialStorage:
    root: Path

    @classmethod
    def from_setting(cls, path: Path) -> "LocalMaterialStorage":
        root = (REPOSITORY_ROOT / path).resolve()
        local = (REPOSITORY_ROOT / ".local").resolve()
        if root.is_relative_to(REPOSITORY_ROOT) and not root.is_relative_to(local):
            raise ValueError("Material storage inside the repository must be under .local.")
        return cls(root)

    def path(self, key: str) -> Path:
        if len(key) != 32 or any(char not in "0123456789abcdef" for char in key):
            raise ValueError("Invalid material storage key.")
        path = self.root / key
        if path.resolve().parent != self.root or path.is_symlink():
            raise ValueError("Invalid material storage path.")
        return path

    def put(self, source: BinaryIO) -> str:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        key = uuid4().hex
        target = self.path(key)
        temporary: Path | None = None
        try:
            with NamedTemporaryFile(dir=self.root, prefix=".upload-", delete=False) as pending:
                temporary = Path(pending.name)
                source.seek(0)
                copyfileobj(source, pending)
            temporary.replace(target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return key

    def open(self, key: str) -> BinaryIO:
        return self.path(key).open("rb")

    def remove(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)
