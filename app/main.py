from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

import pandas as pd
try:
    from charset_normalizer import from_bytes
except ImportError:  # Keep startup working until project dependencies are installed.
    from_bytes = None
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.auth import get_current_user
from app.auth_config import get_auth_settings
from app.auth_scope import (
    claim_legacy_projects,
    configure as configure_ownership,
    current_user_id,
    require_dataset_owner,
    require_project_owner,
    reset_current_user,
    set_current_user,
)
from app.services.preparation import apply_pipeline, preview_records, quality_report, visualization_summary
from app.services.schema_utils import apply_schema_types, build_schema
from app.copilot.router import router as copilot_router

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = Path(os.environ.get("PYBI_HOME", ROOT / "storage")).expanduser().resolve()
PROJECTS_ROOT = DATA_ROOT / "projects"
DB_PATH = DATA_ROOT / "catalog.sqlite3"
MAX_UPLOAD = 50 * 1024 * 1024
MAX_PENDING_BYTES = 250 * 1024 * 1024
MAX_PENDING_TOKENS = 100
PENDING_TTL_SECONDS = 30 * 60
SUPPORTED = {".csv", ".xlsx", ".xls"}
PENDING: dict[str, dict[str, Any]] = {}

# Set False only for a local demo; keep True for authenticated workspaces.
AUTH_REQUIRED = True
LOCAL_TEST_USER_ID = "local-test-user"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="PyBI Studio API", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "app" / "templates")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def init_db() -> None:
    PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
          folder_name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          owner_id TEXT
        );
        CREATE TABLE IF NOT EXISTS datasets (
          id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
          name TEXT NOT NULL, original_filename TEXT NOT NULL, format TEXT NOT NULL,
          imported_at TEXT NOT NULL, updated_at TEXT NOT NULL, active_version_id TEXT,
          row_count INTEGER NOT NULL, column_count INTEGER NOT NULL, schema_json TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'ready'
        );
        CREATE TABLE IF NOT EXISTS versions (
          id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
          number INTEGER NOT NULL, label TEXT NOT NULL, kind TEXT NOT NULL, parent_id TEXT,
          relative_path TEXT NOT NULL, sha256 TEXT NOT NULL, row_count INTEGER NOT NULL,
          column_count INTEGER NOT NULL, schema_json TEXT NOT NULL, created_at TEXT NOT NULL,
          description TEXT NOT NULL DEFAULT '', UNIQUE(dataset_id, number)
        );
        CREATE INDEX IF NOT EXISTS idx_datasets_project ON datasets(project_id);
        CREATE INDEX IF NOT EXISTS idx_versions_dataset ON versions(dataset_id, number);
        CREATE TABLE IF NOT EXISTS preparation_runs (
          id TEXT PRIMARY KEY,
          project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
          dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
          input_version_id TEXT NOT NULL,
          output_version_id TEXT NOT NULL,
          operations_json TEXT NOT NULL,
          fitted_json TEXT NOT NULL,
          metrics_json TEXT NOT NULL,
          status TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_preparation_runs_dataset
          ON preparation_runs(dataset_id, created_at DESC);
        CREATE TABLE IF NOT EXISTS demo_project_instances (
          owner_id TEXT NOT NULL,
          demo_key TEXT NOT NULL,
          project_id TEXT NOT NULL UNIQUE REFERENCES projects(id) ON DELETE CASCADE,
          PRIMARY KEY(owner_id, demo_key)
        );
        """)
        project_columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
        if "owner_id" not in project_columns:
            conn.execute("ALTER TABLE projects ADD COLUMN owner_id TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner_id)")


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)


class ProjectRename(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ImportConfirm(BaseModel):
    tokens: list[str] = Field(min_length=1, max_length=20)
    project_id: str | None = None
    project_name: str | None = Field(default=None, max_length=80)


class VersionOperation(BaseModel):
    operation: str
    params: dict[str, Any] = Field(default_factory=dict)
    column: str | None = None
    value: Any | None = None


class PipelineRequest(BaseModel):
    parent_version_id: str | None = None
    operations: list[VersionOperation] = Field(min_length=1, max_length=20)


class VersionCreate(PipelineRequest):
    description: str = Field(default="Processed version", max_length=200)


def normalize_pipeline(operations: list[VersionOperation]) -> list[dict[str, Any]]:
    normalized = []
    aliases = {
        "drop_missing": ("fill_missing", {"strategy": "drop_rows"}),
        "cast_numeric": ("cast_type", {"target": "float"}),
        "rename_column": ("manage_columns", {"action": "rename"}),
    }
    for step in operations:
        operation = step.operation
        params = dict(step.params)
        if operation in aliases:
            operation, defaults = aliases[operation]
            params = {**defaults, **params}
        if step.column is not None:
            params.setdefault("column", step.column)
        if step.value is not None:
            if step.operation == "rename_column":
                params.setdefault("to", step.value)
            else:
                params.setdefault("value", step.value)
        if step.operation == "rename_column" and step.column:
            params.setdefault("from", step.column)
        normalized.append({"operation": operation, "params": params})
    return normalized


def clean_name(value: str) -> str:
    name = " ".join(value.strip().split())
    if not name or len(name) > 80 or any(ord(c) < 32 for c in name):
        raise HTTPException(422, "Enter a project or dataset name up to 80 characters.")
    return name


def safe_filename(name: str) -> str:
    return Path(name.replace("\\", "/")).name[:180] or "dataset.csv"


def project_path(project_id: str) -> Path:
    owner_id = current_user_id()
    with db() as conn:
        row = conn.execute(
            "SELECT folder_name FROM projects WHERE id=? AND owner_id=?",
            (project_id, owner_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Project not found.")
    candidate = (PROJECTS_ROOT / row["folder_name"]).resolve()
    if candidate.parent != PROJECTS_ROOT.resolve():
        raise HTTPException(400, "Project storage reference is invalid.")
    return candidate


def make_project(name: str, description: str = "") -> dict[str, Any]:
    name = clean_name(name)
    project_id = str(uuid.uuid4())
    folder = f"{re.sub(r'[^a-zA-Z0-9_-]+', '-', name).strip('-_').lower()[:48] or 'project'}-{project_id[:8]}"
    path = PROJECTS_ROOT / folder
    path.mkdir(parents=True, exist_ok=False)
    (path / "datasets").mkdir()
    stamp = now()
    try:
        with db() as conn:
            conn.execute("""INSERT INTO projects(
                id,name,description,folder_name,created_at,updated_at,owner_id
            ) VALUES(?,?,?,?,?,?,?)""",
                (project_id, name, description.strip(), folder, stamp, stamp, current_user_id()))
    except Exception:
        shutil.rmtree(path, ignore_errors=True)
        raise
    return {"id": project_id, "name": name, "description": description.strip(), "created_at": stamp, "updated_at": stamp}


def parse_upload(filename: str, content: bytes, sheet_name: str | None = None) -> tuple[pd.DataFrame, list[str], dict[str, str | None]]:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(415, "Use a CSV, XLSX, or XLS file.")
    if not content:
        raise HTTPException(422, "This file is empty.")
    try:
        if suffix == ".csv":
            sample = content[:1024 * 1024]
            bom_encoding = None
            if content.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
                bom_encoding = "utf-32"
            elif content.startswith((b"\xff\xfe", b"\xfe\xff")):
                bom_encoding = "utf-16"
            elif content.startswith(b"\xef\xbb\xbf"):
                bom_encoding = "utf-8-sig"
            detected = from_bytes(sample).best() if from_bytes else None
            detected_encoding = detected.encoding if detected else None
            encodings = list(dict.fromkeys(
                encoding for encoding in (bom_encoding, "utf-8-sig", detected_encoding, "cp1252", "latin-1") if encoding
            ))
            last_error = None
            for encoding in encodings:
                try:
                    text_sample = sample.decode(encoding)
                    try:
                        delimiter = csv.Sniffer().sniff(text_sample[:65536], delimiters=",;\t|").delimiter
                    except csv.Error:
                        delimiter = ","
                    frame = pd.read_csv(BytesIO(content), encoding=encoding, sep=delimiter, on_bad_lines="error")
                    return frame, [], {"encoding": encoding, "delimiter": delimiter, "sheet": None}
                except UnicodeDecodeError as exc:
                    last_error = exc
                except (pd.errors.ParserError, ValueError) as exc:
                    last_error = exc
            raise last_error or ValueError("Encoding or delimiter could not be detected")
        book = pd.ExcelFile(BytesIO(content))
        sheets = list(book.sheet_names)
        selected = sheet_name if sheet_name in sheets else sheets[0]
        frame = pd.read_excel(book, sheet_name=selected)
        return frame, sheets, {"encoding": None, "delimiter": None, "sheet": selected}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "The file could not be read. Check its encoding, columns, and Excel sheet.") from exc


def dataframe_info(frame: pd.DataFrame) -> dict[str, Any]:
    schema = build_schema(frame)
    sample = frame.head(12).astype(object).where(pd.notna(frame.head(12)), None).to_dict(orient="records")
    # JSON conversion for timestamps and numpy scalar values.
    sample = json.loads(json.dumps(sample, default=str))
    formula_cells = 0
    for column in frame.select_dtypes(include=["object", "string"]).columns:
        series = frame[column].dropna().astype(str).str.lstrip()
        formula_cells += int(series.str.match(r"^[=+\-@]").sum())
    return {"rows": int(len(frame)), "columns": int(len(frame.columns)), "schema": schema, "sample": sample,
            "warnings": ([f"{formula_cells} formula-like cell(s) will be neutralized on spreadsheet export."] if formula_cells else [])}


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def purge_expired_imports(current_time: float | None = None) -> None:
    current_time = time.monotonic() if current_time is None else current_time
    for token, item in list(PENDING.items()):
        created = item.get("created_monotonic")
        if not isinstance(created, (int, float)) or current_time - created >= PENDING_TTL_SECONDS:
            PENDING.pop(token, None)


def ensure_pending_import_capacity(content_size: int) -> None:
    purge_expired_imports()
    pending_bytes = sum(len(item["content"]) for item in PENDING.values())
    if len(PENDING) >= MAX_PENDING_TOKENS or pending_bytes + content_size > MAX_PENDING_BYTES:
        raise HTTPException(
            429,
            "Pending import previews are full. Confirm your queued imports or wait for previews to expire.",
        )


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"auth_required": AUTH_REQUIRED},
    )


def render_auth_page(request: Request, page: str) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name=f"auth/{page}.html",
        context={},
    )


@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request):
    return render_auth_page(request, "signup")


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return render_auth_page(request, "login")


@app.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request):
    return render_auth_page(request, "forgot-password")


@app.get("/reset-password", response_class=HTMLResponse)
def reset_password_page(request: Request):
    return render_auth_page(request, "reset-password")


@app.get("/auth/callback", response_class=HTMLResponse)
def auth_callback_page(request: Request):
    return render_auth_page(request, "callback")


@app.get("/api/auth/config")
def auth_config():
    settings = get_auth_settings()
    if not settings.is_configured:
        missing = []
        if not settings.supabase_url.strip():
            missing.append("SUPABASE_URL")
        if not settings.supabase_publishable_key.strip():
            missing.append("SUPABASE_PUBLISHABLE_KEY")
        raise HTTPException(
            status_code=503,
            detail=f"Authentication is not configured. Set {', '.join(missing)} in .env.",
        )
    return {
        "supabaseUrl": settings.supabase_url.rstrip("/"),
        "supabasePublishableKey": settings.supabase_publishable_key,
    }


@app.get("/api/v1/auth/me")
def auth_me(user: dict[str, Any] = Depends(get_current_user)):
    return {
        "id": user["sub"],
        "email": user.get("email"),
        "role": user.get("role"),
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "PyBI Studio API"}


@app.get("/api/projects")
def list_projects(search: str = ""):
    term = f"%{search.strip()}%"
    owner_id = current_user_id()
    with db() as conn:
        rows = conn.execute("""SELECT p.*, (SELECT COUNT(*) FROM datasets d WHERE d.project_id=p.id AND d.status='ready') datasets,
             (SELECT COUNT(*) FROM versions v JOIN datasets d ON d.id=v.dataset_id WHERE d.project_id=p.id) versions
             FROM projects p WHERE p.owner_id=? AND p.name LIKE ? ORDER BY p.updated_at DESC""",
            (owner_id, term)).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/projects", status_code=201)
def create_project(payload: ProjectCreate):
    try:
        return make_project(payload.name, payload.description)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "A project with that name already exists.") from exc


@app.get("/api/demo-projects")
def list_demo_project_catalog():
    from app.services.demo_projects import list_demo_catalog

    return {"projects": list_demo_catalog(parse_upload)}


@app.get("/api/demo-projects/{demo_key}")
def get_demo_project_preview(demo_key: str):
    from app.services.demo_projects import read_demo_preview

    try:
        return read_demo_preview(demo_key, parse_upload)
    except KeyError as error:
        raise HTTPException(404, str(error)) from error


@app.post("/api/demo-projects/{demo_key}/copy", status_code=201)
def create_demo_project_copy(demo_key: str):
    from app.services.demo_projects import copy_demo_project

    try:
        project = copy_demo_project(
            demo_key,
            current_user_id(),
            database=db,
            projects_root=PROJECTS_ROOT,
            make_project=make_project,
            parse_upload=parse_upload,
        )
    except KeyError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return project


@app.post("/api/demo-projects/initialize")
def legacy_demo_project_catalog():
    """Keep older clients safe: initialization now only lists packaged examples."""
    from app.services.demo_projects import list_demo_catalog

    return {"projects": list_demo_catalog(parse_upload)}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    with db() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Project not found.")
    project_path(project_id)
    return dict(row)


@app.patch("/api/projects/{project_id}")
def rename_project(project_id: str, payload: ProjectRename):
    project_path(project_id)
    name = clean_name(payload.name)
    with db() as conn:
        result = conn.execute("UPDATE projects SET name=?,updated_at=? WHERE id=? AND owner_id=?",
                              (name, now(), project_id, current_user_id()))
        if not result.rowcount:
            raise HTTPException(404, "Project not found.")
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    return dict(row)


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str, confirm: bool = False):
    if not confirm:
        raise HTTPException(409, "Confirm project deletion first.")
    path = project_path(project_id)
    with db() as conn:
        if path.is_symlink():
            raise HTTPException(400, "Project storage cannot be a symbolic link.")
        shutil.rmtree(path)
        conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
    return {"deleted": True}


@app.post("/api/import/preview")
async def preview_import(file: UploadFile = File(...), sheet_name: str | None = Form(default=None)):
    filename = safe_filename(file.filename or "dataset.csv")
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(415, "Use a CSV, XLSX, or XLS file.")
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "Each upload is limited to 50 MB.")
    ensure_pending_import_capacity(len(content))
    frame, sheets, parse_settings = await run_in_threadpool(
        parse_upload,
        filename,
        content,
        sheet_name,
    )
    if len(frame.columns) == 0:
        raise HTTPException(422, "The file has no columns.")
    info = await run_in_threadpool(dataframe_info, frame)
    ensure_pending_import_capacity(len(content))
    token = str(uuid.uuid4())
    PENDING[token] = {"filename": filename, "content": content, "suffix": suffix,
                      "sheet": parse_settings["sheet"], "encoding": parse_settings["encoding"],
                      "delimiter": parse_settings["delimiter"], "owner_id": current_user_id(),
                      "info": info, "created": now(), "created_monotonic": time.monotonic()}
    return {"token": token, "filename": filename, "format": suffix[1:].upper(), "size_bytes": len(content),
            **parse_settings, "sheets": sheets,
            **info}


@app.post("/api/import/confirm", status_code=201)
def confirm_import(payload: ImportConfirm):
    purge_expired_imports()
    items = []
    for token in payload.tokens:
        item = PENDING.get(token)
        if item is None:
            raise HTTPException(410, "An import preview expired. Preview the file again.")
        if item.get("owner_id") != current_user_id():
            raise HTTPException(404, "Import preview not found.")
        items.append((token, item))

    incoming_sources: set[tuple[str, str | None]] = set()
    for _, item in items:
        signature = (hashlib.sha256(item["content"]).hexdigest(), item.get("sheet"))
        if signature in incoming_sources:
            raise HTTPException(409, "The same dataset is included more than once in this import.")
        incoming_sources.add(signature)

    if payload.project_id:
        project_path(payload.project_id)
        with db() as conn:
            existing_sources = conn.execute(
                """SELECT v.sha256, v.description, d.format FROM versions v
                JOIN datasets d ON d.id=v.dataset_id
                WHERE d.project_id=? AND v.kind='original' AND d.status='ready'""",
                (payload.project_id,),
            ).fetchall()
        for _, item in items:
            incoming_hash = hashlib.sha256(item["content"]).hexdigest()
            incoming_sheet = item.get("sheet")
            for existing in existing_sources:
                if existing["sha256"] != incoming_hash:
                    continue
                description = existing["description"] or ""
                marker = "sheet/encoding: "
                existing_sheet = description.rsplit(marker, 1)[-1] if marker in description else None
                if existing["format"] == "CSV" or existing_sheet is None or existing_sheet == str(incoming_sheet):
                    raise HTTPException(
                        409,
                        "This dataset has already been imported into the selected project.",
                    )
        project_id = payload.project_id
        created_project = False
    else:
        first_stem = Path(items[0][1]["filename"]).stem
        project = make_project(payload.project_name or first_stem or "New Project")
        project_id = project["id"]
        created_project = True
    root = project_path(project_id)
    created_paths: list[Path] = []
    created_ids: list[str] = []
    try:
        with db() as conn:
            for token, item in items:
                frame, _, parse_settings = parse_upload(item["filename"], item["content"], item["sheet"])
                dataset_id = str(uuid.uuid4())
                version_id = str(uuid.uuid4())
                dataset_dir = root / "datasets" / dataset_id / "versions" / "v0001"
                dataset_dir.mkdir(parents=True, exist_ok=False)
                created_paths.append(root / "datasets" / dataset_id)
                source_name = safe_filename(item["filename"])
                suffix = Path(source_name).suffix.lower()
                artifact_name = "source" + suffix
                artifact = dataset_dir / artifact_name
                with artifact.open("xb") as stream:
                    stream.write(item["content"])
                    stream.flush()
                    os.fsync(stream.fileno())
                relative = artifact.relative_to(root).as_posix()
                info = dataframe_info(frame)
                stamp = now()
                schema_json = json.dumps(info["schema"], ensure_ascii=False)
                dataset_name = clean_name(Path(source_name).stem)
                conn.execute("""INSERT INTO datasets(id,project_id,name,original_filename,format,imported_at,updated_at,
                    active_version_id,row_count,column_count,schema_json,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (dataset_id, project_id, dataset_name, source_name, suffix[1:].upper(), stamp, stamp, version_id,
                     info["rows"], info["columns"], schema_json, "ready"))
                conn.execute("""INSERT INTO versions(id,dataset_id,number,label,kind,parent_id,relative_path,sha256,
                    row_count,column_count,schema_json,created_at,description) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (version_id, dataset_id, 1, "v1 · Original", "original", None, relative, checksum(artifact),
                     info["rows"], info["columns"], schema_json, stamp,
                     f"Imported from {source_name}; encoding: {parse_settings['encoding'] or 'n/a'}; delimiter: {parse_settings['delimiter'] or 'n/a'}; sheet/encoding: {item['sheet']}"))
                created_ids.append(dataset_id)
                PENDING.pop(token, None)
            conn.execute("UPDATE projects SET updated_at=? WHERE id=?", (now(), project_id))
    except Exception:
        for path in created_paths:
            shutil.rmtree(path, ignore_errors=True)
        if created_project:
            shutil.rmtree(root, ignore_errors=True)
            with db() as conn:
                conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
        raise
    with db() as conn:
        rows = conn.execute("SELECT * FROM datasets WHERE id IN (%s)" % ",".join("?" * len(created_ids)), created_ids).fetchall()
    return {"project_id": project_id, "created_project": created_project, "datasets": [dict(row) for row in rows]}


@app.get("/api/projects/{project_id}/datasets")
def list_datasets(project_id: str, search: str = ""):
    project_path(project_id)
    owner_id = current_user_id()
    with db() as conn:
        rows = conn.execute("""SELECT d.*, (SELECT COUNT(*) FROM versions v WHERE v.dataset_id=d.id) version_count,
            (SELECT number FROM versions v WHERE v.id=d.active_version_id) active_version_number
            FROM datasets d JOIN projects p ON p.id=d.project_id
            WHERE d.project_id=? AND p.owner_id=? AND d.status='ready' AND d.name LIKE ? ORDER BY d.updated_at DESC""",
            (project_id, owner_id, f"%{search.strip()}%")).fetchall()
    return [{**dict(row), "schema": json.loads(row["schema_json"])} for row in rows]


@app.patch("/api/datasets/{dataset_id}")
def rename_dataset(dataset_id: str, name: str = Form(...)):
    require_dataset_owner(dataset_id)
    name = clean_name(name)
    with db() as conn:
        result = conn.execute("""UPDATE datasets SET name=?,updated_at=?
            WHERE id=? AND status='ready' AND project_id IN
            (SELECT id FROM projects WHERE owner_id=?)""",
            (name, now(), dataset_id, current_user_id()))
        if not result.rowcount:
            raise HTTPException(404, "Dataset not found.")
        row = conn.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
    return dict(row)


@app.delete("/api/datasets/{dataset_id}")
def delete_dataset(dataset_id: str, confirm: bool = False):
    require_dataset_owner(dataset_id)
    if not confirm:
        raise HTTPException(409, "Confirm dataset deletion first.")
    with db() as conn:
        row = conn.execute("""SELECT d.* FROM datasets d JOIN projects p ON p.id=d.project_id
            WHERE d.id=? AND d.status='ready' AND p.owner_id=?""",
            (dataset_id, current_user_id())).fetchone()
        if row is None:
            raise HTTPException(404, "Dataset not found.")
        parent = conn.execute("SELECT folder_name FROM projects WHERE id=?", (row["project_id"],)).fetchone()
        root = (PROJECTS_ROOT / parent["folder_name"]).resolve()
        dataset_dir = (root / "datasets" / dataset_id).resolve()
        if dataset_dir.parent != (root / "datasets").resolve() or dataset_dir.is_symlink():
            raise HTTPException(400, "Dataset storage reference is invalid.")
        shutil.rmtree(dataset_dir)
        conn.execute("DELETE FROM datasets WHERE id=?", (dataset_id,))
        conn.execute("UPDATE projects SET updated_at=? WHERE id=?", (now(), row["project_id"]))
    return {"deleted": True}


def get_dataset(dataset_id: str) -> tuple[sqlite3.Row, Path]:
    owner_id = current_user_id()
    with db() as conn:
        dataset = conn.execute("""SELECT d.* FROM datasets d JOIN projects p ON p.id=d.project_id
            WHERE d.id=? AND d.status='ready' AND p.owner_id=?""",
            (dataset_id, owner_id)).fetchone()
        if dataset is None:
            raise HTTPException(404, "Dataset not found.")
        project = conn.execute("SELECT folder_name FROM projects WHERE id=?", (dataset["project_id"],)).fetchone()
    root = (PROJECTS_ROOT / project["folder_name"]).resolve()
    return dataset, root


def read_version(dataset_id: str, version_id: str | None = None) -> tuple[sqlite3.Row, Path, pd.DataFrame]:
    dataset, root = get_dataset(dataset_id)
    with db() as conn:
        version = conn.execute("SELECT * FROM versions WHERE dataset_id=? AND id=?", (dataset_id, version_id or dataset["active_version_id"])).fetchone()
    if version is None:
        raise HTTPException(404, "Dataset version not found.")
    artifact = (root / version["relative_path"]).resolve()
    if root not in artifact.parents or not artifact.is_file() or artifact.is_symlink():
        raise HTTPException(410, "The dataset version artifact is missing.")
    if checksum(artifact) != version["sha256"]:
        raise HTTPException(409, "This dataset version failed its integrity check.")
    try:
        frame, _, _ = parse_upload(artifact.name, artifact.read_bytes(), None)
    except HTTPException as exc:
        raise HTTPException(422, "This dataset version could not be read.") from exc
    frame = apply_schema_types(frame, json.loads(version["schema_json"]))
    return version, artifact, frame


@app.get("/api/datasets/{dataset_id}/versions")
def list_versions(dataset_id: str):
    get_dataset(dataset_id)
    with db() as conn:
        rows = conn.execute("SELECT * FROM versions WHERE dataset_id=? ORDER BY number DESC", (dataset_id,)).fetchall()
        dataset = conn.execute("SELECT active_version_id FROM datasets WHERE id=?", (dataset_id,)).fetchone()
    return [{**dict(row), "schema": json.loads(row["schema_json"]), "active": row["id"] == dataset["active_version_id"]} for row in rows]


@app.post("/api/datasets/{dataset_id}/versions/{version_id}/activate")
def activate_version(dataset_id: str, version_id: str):
    read_version(dataset_id, version_id)
    with db() as conn:
        conn.execute("UPDATE datasets SET active_version_id=?,updated_at=? WHERE id=?", (version_id, now(), dataset_id))
    return {"active_version_id": version_id}


@app.post("/api/datasets/{dataset_id}/versions", status_code=201)
def create_version(dataset_id: str, payload: VersionCreate):
    dataset, root = get_dataset(dataset_id)
    parent_id = payload.parent_version_id or dataset["active_version_id"]
    parent, _, frame = read_version(dataset_id, parent_id)
    before_quality = quality_report(frame)
    operations = normalize_pipeline(payload.operations)
    try:
        frame, applied = apply_pipeline(frame, operations)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    info = dataframe_info(frame)
    with db() as conn:
        number = int(conn.execute("SELECT COALESCE(MAX(number),0)+1 FROM versions WHERE dataset_id=?", (dataset_id,)).fetchone()[0])
    version_id = str(uuid.uuid4())
    target_dir = root / "datasets" / dataset_id / "versions" / f"v{number:04d}"
    stamp = now()
    run_id = str(uuid.uuid4())
    try:
        target_dir.mkdir(parents=True, exist_ok=False)
        artifact = target_dir / "data.csv"
        temporary_artifact = target_dir / ".data.csv.tmp"
        frame.to_csv(temporary_artifact, index=False)
        temporary_artifact.replace(artifact)
        relative = artifact.relative_to(root).as_posix()
        metrics = {"before": before_quality, "after": quality_report(frame)}
        schema_json = json.dumps(info["schema"], ensure_ascii=False)
        operations_json = json.dumps(operations, ensure_ascii=False, default=str)
        fitted_json = json.dumps(applied, ensure_ascii=False, default=str)
        metrics_json = json.dumps(metrics, ensure_ascii=False, default=str)
        with db() as conn:
            conn.execute("""INSERT INTO versions(id,dataset_id,number,label,kind,parent_id,relative_path,sha256,row_count,
                column_count,schema_json,created_at,description) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (version_id,dataset_id,number,f"v{number} · Processed","processed",parent_id,relative,checksum(artifact),
                 info["rows"],info["columns"],schema_json,stamp,payload.description))
            conn.execute("UPDATE datasets SET active_version_id=?,row_count=?,column_count=?,schema_json=?,updated_at=? WHERE id=?",
                         (version_id,info["rows"],info["columns"],schema_json,stamp,dataset_id))
            conn.execute("UPDATE projects SET updated_at=? WHERE id=?",(stamp,dataset["project_id"]))
            conn.execute("""INSERT INTO preparation_runs(
                id,project_id,dataset_id,input_version_id,output_version_id,
                operations_json,fitted_json,metrics_json,status,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (run_id,dataset["project_id"],dataset_id,parent_id,version_id,
                 operations_json,fitted_json,metrics_json,"completed",stamp))
    except Exception:
        shutil.rmtree(target_dir, ignore_errors=True)
        raise
    return {"id":version_id,"dataset_id":dataset_id,"number":number,"label":f"v{number} · Processed","kind":"processed",
            "parent_id":parent_id,"row_count":info["rows"],"column_count":info["columns"],"sha256":checksum(artifact),
            "created_at":stamp,"run_id":run_id}


@app.post("/api/datasets/{dataset_id}/pipeline/preview")
def preview_pipeline(dataset_id: str, payload: PipelineRequest):
    dataset, _ = get_dataset(dataset_id)
    parent_id = payload.parent_version_id or dataset["active_version_id"]
    parent, _, before_frame = read_version(dataset_id, parent_id)
    operations = normalize_pipeline(payload.operations)
    try:
        after_frame, applied = apply_pipeline(before_frame, operations)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    duplicate_step = next((step for step in operations if step["operation"] == "drop_duplicates"), None)
    duplicate_details = None
    if duplicate_step:
        duplicate_columns = duplicate_step["params"].get("columns") or None
        duplicate_rows = before_frame.loc[
            before_frame.duplicated(subset=duplicate_columns, keep=False)
        ]
        duplicate_groups = duplicate_rows.drop_duplicates(subset=duplicate_columns)
        duplicate_details = {
            "groups": int(len(duplicate_groups)),
            "rows": int(len(duplicate_rows)),
            "sample": preview_records(duplicate_rows, limit=20),
        }
    return {
        "dataset_id": dataset_id,
        "input_version_id": parent["id"],
        "operations": applied,
        "before": {"quality": quality_report(before_frame), "sample": preview_records(before_frame)},
        "after": {"quality": quality_report(after_frame), "sample": preview_records(after_frame)},
        "visualizations": visualization_summary(before_frame, after_frame),
        "duplicate_groups": duplicate_details,
        "sample_limit": 50,
    }


@app.get("/api/datasets/{dataset_id}/pipeline/history")
def list_pipeline_history(dataset_id: str):
    get_dataset(dataset_id)
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM preparation_runs WHERE dataset_id=? ORDER BY created_at DESC LIMIT 100",
            (dataset_id,),
        ).fetchall()
    return [
        {
            **dict(row),
            "operations": json.loads(row["operations_json"]),
            "fitted": json.loads(row["fitted_json"]),
            "metrics": json.loads(row["metrics_json"]),
        }
        for row in rows
    ]


@app.get("/api/datasets/{dataset_id}/profile")
def profile_dataset(dataset_id: str, version_id: str | None = None):
    from app.services.profiler import profile_dataset_frame

    version, artifact, frame = read_version(dataset_id, version_id)
    return profile_dataset_frame(frame, version_id=version["id"], artifact_path=artifact)

@app.get("/api/datasets/{dataset_id}/export")
def export_dataset(dataset_id: str, version_id: str | None = None):
    version, artifact, frame = read_version(dataset_id, version_id)
    dataset, _ = get_dataset(dataset_id)
    # Export a spreadsheet-safe copy while preserving the immutable stored artifact.
    for col in frame.select_dtypes(include=["object", "string"]).columns:
        frame[col] = frame[col].map(lambda value: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value)
    filename = Path(dataset["original_filename"]).stem + ("_" + version["label"].split(" · ")[0] if version["number"] > 1 else "") + ".csv"
    content = frame.to_csv(index=False).encode("utf-8-sig")
    from fastapi.responses import Response
    return Response(content, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


init_db()
configure_ownership(db)
copilot_router.configure(db)

PUBLIC_API_PATHS = {"/api/auth/config", "/api/health"}


@app.middleware("http")
async def authenticate_workspace_api(request: Request, call_next):
    if not request.url.path.startswith("/api/") or request.url.path in PUBLIC_API_PATHS:
        return await call_next(request)

    if not AUTH_REQUIRED:
        # Keep local data ownership behavior while temporarily skipping sign-in.
        claim_legacy_projects(LOCAL_TEST_USER_ID)
        user_token = set_current_user(LOCAL_TEST_USER_ID)
        try:
            return await call_next(request)
        finally:
            reset_current_user(user_token)

    authorization = request.headers.get("Authorization", "")
    scheme, separator, access_token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not access_token.strip():
        return JSONResponse(
            {"detail": "Authentication required."},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user = await run_in_threadpool(
            get_current_user,
            HTTPAuthorizationCredentials(scheme=scheme, credentials=access_token.strip())
        )
    except HTTPException as error:
        return JSONResponse(
            {"detail": error.detail},
            status_code=error.status_code,
            headers=error.headers or {},
        )

    await run_in_threadpool(claim_legacy_projects, user["sub"])
    user_token = set_current_user(user["sub"])
    request.state.user = user
    try:
        return await call_next(request)
    finally:
        reset_current_user(user_token)


@app.middleware("http")
async def protect_auth_callback(request: Request, call_next):
    if request.url.path == "/auth/callback":
        # Callback query strings contain one-time codes and must not enter access logs.
        request.scope["query_string"] = b""
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


from app.api import archive as archive_api

archive_api.configure(DB_PATH, PROJECTS_ROOT)
app.include_router(archive_api.router)

from app.api import analysis as analysis_api

analysis_api.configure(db, get_dataset, read_version)
app.include_router(analysis_api.router)

from app.api import ml as ml_api

ml_api.configure(db, get_dataset, read_version, project_path)
app.include_router(ml_api.router)

from app.api import merge as merge_api

merge_api.configure(db, get_dataset, read_version, project_path)
app.include_router(merge_api.router)

app.include_router(copilot_router)
