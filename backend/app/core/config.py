import os
from pathlib import Path
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


def loopback_ollama_url(value: str) -> str:
    url = urlsplit(value)
    if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"}
            or url.username is not None or url.password is not None or url.path not in {"", "/"}
            or url.query or url.fragment):
        raise ValueError("Ollama must use a local loopback HTTP origin.")
    host = "[::1]" if url.hostname == "::1" else "127.0.0.1"
    port = 11434 if url.port is None else url.port
    if port == 0:
        raise ValueError("Choose a nonzero local Ollama port.")
    return f"http://{host}:{port}"


def default_threads() -> int:
    # Half the logical CPUs, from 4 to 8. On a 14-core laptop CPU, qwen3:4b
    # generated about 8 tokens/s with 4 threads and about 9.7 tokens/s with 8.
    return min(8, max(4, (os.cpu_count() or 8) // 2))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LECTURER_AGENT_",
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite:///./.local/data/lecturer-agent.sqlite3"
    session_cookie_secure: bool = False
    ai_provider: Literal["", "disabled", "mock", "ollama"] = "ollama"
    student_agent_demo: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:4b"
    student_ollama_model: str | None = None
    ollama_timeout_seconds: float = Field(default=120, ge=1, le=300)
    ollama_connect_timeout_seconds: float = Field(default=3, ge=0.1, le=10)
    ollama_threads: int = Field(default_factory=default_threads, ge=1, le=32)
    # Loading qwen3:4b from disk took about 10 s, so keep it loaded through a class session.
    ollama_keep_alive: str = Field(default="30m", pattern=r"^(0|[1-9][0-9]?[smh])$")

    @field_validator("ollama_base_url")
    @classmethod
    def validate_ollama_url(cls, value: str) -> str:
        return loopback_ollama_url(value)

    @field_validator("ollama_model", "student_ollama_model")
    @classmethod
    def validate_ollama_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,79}:[A-Za-z0-9][A-Za-z0-9._-]{0,39}", value)
                or any(part in value.casefold() for part in (":cloud", "-cloud"))):
            raise ValueError("Choose an explicitly tagged, locally installed model.")
        return value
    material_storage_dir: Path = Path(".local/materials")
    material_max_upload_bytes: int = Field(default=20 * 1024 * 1024, gt=0, le=100 * 1024 * 1024)
