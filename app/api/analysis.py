"""Dataset comparison, dashboard, and advanced analysis endpoints."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.analysis import exploratory_summary, run_advanced_analysis, version_diff

router = APIRouter(tags=["analysis"])
_database: Callable | None = None
_get_dataset: Callable | None = None
_read_version: Callable | None = None


def configure(database: Callable, get_dataset: Callable, read_version: Callable) -> None:
    global _database, _get_dataset, _read_version
    _database = database
    _get_dataset = get_dataset
    _read_version = read_version
    with database() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS dashboards (
              id TEXT PRIMARY KEY,
              project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
              name TEXT NOT NULL,
              config_json TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS analysis_runs (
              id TEXT PRIMARY KEY,
              project_id TEXT NOT NULL,
              dataset_id TEXT NOT NULL,
              version_id TEXT NOT NULL,
              kind TEXT NOT NULL,
              result_json TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            """
        )


def _services() -> tuple[Callable, Callable, Callable]:
    if _database is None or _get_dataset is None or _read_version is None:
        raise HTTPException(503, "Analysis services are not ready.")
    return _database, _get_dataset, _read_version


def _check_dataset_project(project_id: str, dataset_id: str, get_dataset: Callable) -> dict:
    dataset, _ = get_dataset(dataset_id)
    if dataset["project_id"] != project_id:
        raise HTTPException(409, "The selected dataset does not belong to this project.")
    return dataset


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DatasetSelection(BaseModel):
    dataset_id: str
    version_id: str | None = None


class DatasetCompare(BaseModel):
    project_id: str
    datasets: list[DatasetSelection] = Field(min_length=2, max_length=8)


class DashboardSave(BaseModel):
    project_id: str
    name: str = Field(min_length=1, max_length=80)
    config: dict[str, Any]


class AnalysisRun(BaseModel):
    project_id: str
    dataset_id: str
    version_id: str | None = None
    method: str
    features: list[str] = Field(default_factory=list, max_length=40)
    parameters: dict[str, Any] = Field(default_factory=dict)


@router.post("/api/compare")
def compare_datasets(payload: DatasetCompare):
    database, get_dataset, read_version = _services()
    seen: set[tuple[str, str | None]] = set()
    summaries = []
    column_sets = []

    for selected in payload.datasets:
        key = (selected.dataset_id, selected.version_id)
        if key in seen:
            raise HTTPException(422, "The same dataset version cannot be selected twice.")
        seen.add(key)
        dataset = _check_dataset_project(payload.project_id, selected.dataset_id, get_dataset)
        version, _, frame = read_version(selected.dataset_id, selected.version_id)
        columns = [str(column) for column in frame.columns]
        column_sets.append(set(columns))
        summaries.append(
            {
                "dataset_id": selected.dataset_id,
                "name": dataset["name"],
                "version_id": version["id"],
                "version": version["label"],
                "rows": int(len(frame)),
                "columns": len(columns),
                "missing_cells": int(frame.isna().sum().sum()),
                "duplicate_rows": int(frame.duplicated().sum()),
                "field_names": columns,
            }
        )

    shared_columns = set.intersection(*column_sets)
    all_columns = set.union(*column_sets)
    return {
        "datasets": summaries,
        "shared_columns": sorted(shared_columns),
        "all_columns": sorted(all_columns),
        "columns_not_shared": sorted(all_columns - shared_columns),
    }


@router.get("/api/datasets/{dataset_id}/compare")
def compare_versions(dataset_id: str, left: str, right: str):
    _, get_dataset, read_version = _services()
    get_dataset(dataset_id)
    left_version, _, left_frame = read_version(dataset_id, left)
    right_version, _, right_frame = read_version(dataset_id, right)
    result = version_diff(left_frame, right_frame)
    result["dataset_id"] = dataset_id
    result["left"].update({"id": left_version["id"], "label": left_version["label"]})
    result["right"].update({"id": right_version["id"], "label": right_version["label"]})
    return result


@router.get("/api/datasets/{dataset_id}/eda")
def read_eda(dataset_id: str, version_id: str | None = None):
    _, get_dataset, read_version = _services()
    get_dataset(dataset_id)
    version, _, frame = read_version(dataset_id, version_id)
    return {"version_id": version["id"], **exploratory_summary(frame)}


@router.post("/api/dashboards", status_code=201)
def save_dashboard(payload: DashboardSave):
    database, get_dataset, _ = _services()
    clean_name = " ".join(payload.name.strip().split())
    if not clean_name:
        raise HTTPException(422, "Enter a dashboard name.")
    config_text = json.dumps(payload.config, ensure_ascii=False)
    if len(config_text.encode("utf-8")) > 100_000:
        raise HTTPException(413, "Dashboard configuration exceeds the 100 KB limit.")
    dataset_id = payload.config.get("dataset_id")
    if dataset_id:
        _check_dataset_project(payload.project_id, dataset_id, get_dataset)

    dashboard_id = str(uuid.uuid4())
    stamp = _timestamp()
    with database() as connection:
        project = connection.execute(
            "SELECT id FROM projects WHERE id=?", (payload.project_id,)
        ).fetchone()
        if project is None:
            raise HTTPException(404, "Project not found.")
        connection.execute(
            "INSERT INTO dashboards(id,project_id,name,config_json,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (dashboard_id, payload.project_id, clean_name, config_text, stamp, stamp),
        )
    return {"id": dashboard_id, "project_id": payload.project_id, "name": clean_name, "created_at": stamp}


@router.get("/api/projects/{project_id}/dashboards")
def list_dashboards(project_id: str):
    database, _, _ = _services()
    with database() as connection:
        rows = connection.execute(
            "SELECT * FROM dashboards WHERE project_id=? ORDER BY updated_at DESC",
            (project_id,),
        ).fetchall()
    return [{**dict(row), "config": json.loads(row["config_json"])} for row in rows]


@router.get("/api/dashboards/{dashboard_id}")
def read_dashboard(dashboard_id: str):
    database, _, _ = _services()
    with database() as connection:
        row = connection.execute("SELECT * FROM dashboards WHERE id=?", (dashboard_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Dashboard not found.")
    return {**dict(row), "config": json.loads(row["config_json"])}


@router.delete("/api/dashboards/{dashboard_id}")
def delete_dashboard(dashboard_id: str, confirm_name: str):
    database, _, _ = _services()
    with database() as connection:
        row = connection.execute("SELECT * FROM dashboards WHERE id=?", (dashboard_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Dashboard not found.")
        if row["name"] != confirm_name:
            raise HTTPException(409, "Type the dashboard name to confirm deletion.")
        connection.execute("DELETE FROM dashboards WHERE id=?", (dashboard_id,))
    return {"deleted": True}


@router.post("/api/analytics/runs", status_code=201)
def create_analysis_run(payload: AnalysisRun):
    database, get_dataset, read_version = _services()
    _check_dataset_project(payload.project_id, payload.dataset_id, get_dataset)
    version, _, frame = read_version(payload.dataset_id, payload.version_id)
    try:
        result = run_advanced_analysis(
            frame, payload.method, payload.features, payload.parameters
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        raise HTTPException(422, "The analysis could not run with these features and settings.") from error

    run_id = str(uuid.uuid4())
    stamp = _timestamp()
    result.update(
        {
            "id": run_id,
            "project_id": payload.project_id,
            "dataset_id": payload.dataset_id,
            "version_id": version["id"],
            "checksum": version["sha256"],
            "created_at": stamp,
        }
    )
    with database() as connection:
        connection.execute(
            "INSERT INTO analysis_runs(id,project_id,dataset_id,version_id,kind,result_json,created_at) VALUES(?,?,?,?,?,?,?)",
            (
                run_id,
                payload.project_id,
                payload.dataset_id,
                version["id"],
                payload.method.lower(),
                json.dumps(result, ensure_ascii=False),
                stamp,
            ),
        )
    return result


@router.get("/api/projects/{project_id}/analytics/runs")
def list_analysis_runs(project_id: str):
    database, _, _ = _services()
    with database() as connection:
        rows = connection.execute(
            "SELECT * FROM analysis_runs WHERE project_id=? ORDER BY created_at DESC LIMIT 100",
            (project_id,),
        ).fetchall()
    return [{**dict(row), "result": json.loads(row["result_json"])} for row in rows]
