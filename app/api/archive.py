"""Project archive API routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.auth_scope import current_user_id, require_project_owner
from app.services.project_archive import build_project_archive, import_project_archive

router = APIRouter(prefix="/api/projects", tags=["project archives"])

# The database/storage root is configured by app.main and injected at startup.
_database_path: Path | None = None
_projects_root: Path | None = None


def configure(database_path: Path, projects_root: Path) -> None:
    global _database_path, _projects_root
    _database_path = database_path
    _projects_root = projects_root


def _storage() -> tuple[Path, Path]:
    if _database_path is None or _projects_root is None:
        raise HTTPException(503, "Project storage is not ready.")
    return _database_path, _projects_root


@router.get("/{project_id}/archive")
def export_project(project_id: str):
    database_path, projects_root = _storage()
    require_project_owner(project_id)
    try:
        archive_path = build_project_archive(project_id, database_path, projects_root)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(409, str(error)) from error

    return FileResponse(
        archive_path,
        media_type="application/zip",
        filename=f"pybi-project-{project_id[:8]}.zip",
        background=BackgroundTask(archive_path.unlink, missing_ok=True),
    )


@router.post("/archive/import", status_code=201)
async def import_project(file: UploadFile = File(...)):
    database_path, projects_root = _storage()
    if Path(file.filename or "").suffix.lower() != ".zip":
        raise HTTPException(415, "Choose a project ZIP archive.")
    content = await file.read(250 * 1024 * 1024 + 1)
    if len(content) > 250 * 1024 * 1024:
        raise HTTPException(413, "Project archives are limited to 250 MB.")
    try:
        return await run_in_threadpool(
            import_project_archive,
            content,
            database_path,
            projects_root,
            owner_id=current_user_id(),
        )
    except FileExistsError as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
