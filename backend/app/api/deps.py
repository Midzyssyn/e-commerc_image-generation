from __future__ import annotations

from collections.abc import Generator

from sqlalchemy.orm import Session

from backend.app.repositories.db import get_session


def db_session() -> Generator[Session, None, None]:
    yield from get_session()
