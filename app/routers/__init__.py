from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.database import Database
    from app.maestri_db import MaestriDB

_base_db: Database | None = None
_maestri_db: MaestriDB | None = None


def configure_dbs(base_db: Database, maestri_db: MaestriDB) -> None:
    global _base_db, _maestri_db
    _base_db = base_db
    _maestri_db = maestri_db


def get_base_db() -> Database:
    if _base_db is None:
        raise RuntimeError("Base Database não configurado")
    return _base_db


def get_maestri_db() -> MaestriDB:
    if _maestri_db is None:
        raise RuntimeError("MaestriDB não configurado")
    return _maestri_db
