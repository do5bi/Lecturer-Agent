from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session

from app.core.config import REPOSITORY_ROOT


class Base(DeclarativeBase):
    pass


def build_engine(database_url: str) -> Engine:
    url = make_url(database_url)
    is_sqlite = url.get_backend_name() == "sqlite"

    if is_sqlite and url.database and url.database != ":memory:":
        path = (REPOSITORY_ROOT / url.database).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        url = url.set(database=path.as_posix())

    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)

    if is_sqlite:
        event.listen(engine, "connect", enable_sqlite_foreign_keys)

    return engine


def enable_sqlite_foreign_keys(connection, _record) -> None:
    cursor = connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def database_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


DbSession = Annotated[Session, Depends(database_session)]
