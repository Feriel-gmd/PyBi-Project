"""Request identity and local project ownership helpers."""

from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Callable

from fastapi import HTTPException

_database: Callable | None = None
_current_user_id: ContextVar[str | None] = ContextVar("pybi_current_user_id", default=None)


def configure(database: Callable) -> None:
    global _database
    _database = database


def set_current_user(user_id: str) -> Token:
    return _current_user_id.set(user_id)


def reset_current_user(token: Token) -> None:
    _current_user_id.reset(token)


def current_user_id() -> str:
    user_id = _current_user_id.get()
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user_id


def claim_legacy_projects(user_id: str) -> None:
    """Give pre-account local projects to the first authenticated account."""
    if _database is None:
        raise HTTPException(status_code=503, detail="Project ownership is not ready.")
    with _database() as connection:
        connection.execute(
            "UPDATE projects SET owner_id=? WHERE owner_id IS NULL",
            (user_id,),
        )


def require_project_owner(project_id: str, user_id: str | None = None) -> dict:
    if _database is None:
        raise HTTPException(status_code=503, detail="Project ownership is not ready.")
    owner_id = user_id or current_user_id()
    with _database() as connection:
        project = connection.execute(
            "SELECT * FROM projects WHERE id=? AND owner_id=?",
            (project_id, owner_id),
        ).fetchone()
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return dict(project)


def require_dataset_owner(dataset_id: str, user_id: str | None = None) -> dict:
    if _database is None:
        raise HTTPException(status_code=503, detail="Project ownership is not ready.")
    owner_id = user_id or current_user_id()
    with _database() as connection:
        dataset = connection.execute(
            """SELECT d.*, p.owner_id FROM datasets d
            JOIN projects p ON p.id=d.project_id
            WHERE d.id=? AND d.status='ready' AND p.owner_id=?""",
            (dataset_id, owner_id),
        ).fetchone()
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return dict(dataset)


def require_project_resource_owner(project_id: str) -> dict:
    return require_project_owner(project_id)
