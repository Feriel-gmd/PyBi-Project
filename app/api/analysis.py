"""Dataset comparison, dashboard, and advanced analysis endpoints."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.auth_scope import require_project_owner
from app.services.analysis import exploratory_summary, run_advanced_analysis, version_diff
from app.services.filtering import apply_filters, calculate_kpis, records_for_json
from app.services.visualization import build_chart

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


class DashboardChartUpdate(BaseModel):
    dataset_id: str
    version_id: str | None = None
    chart_config: dict[str, Any]
    filters: list[dict[str, Any]] = Field(default_factory=list, max_length=12)
    kpis: list[dict[str, Any]] = Field(default_factory=list, max_length=8)


class DashboardChartOrder(BaseModel):
    order: list[int] = Field(max_length=100)


def _dashboard_config(row: Any) -> dict[str, Any]:
    config = json.loads(row["config_json"])
    if "charts" not in config:
        if config.get("chart_config"):
            config["charts"] = [{
                "dataset_id": config.get("dataset_id"),
                "version_id": config.get("version_id"),
                "chart_config": config["chart_config"],
                "filters": config.get("filters", []),
                "kpis": config.get("kpis", []),
            }]
        else:
            config["charts"] = []
    return config


def _owned_dashboard(database: Callable, dashboard_id: str) -> Any:
    with database() as connection:
        row = connection.execute("SELECT * FROM dashboards WHERE id=?", (dashboard_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Dashboard not found.")
    require_project_owner(row["project_id"])
    return row


class AnalysisRun(BaseModel):
    project_id: str
    dataset_id: str
    version_id: str | None = None
    method: str
    features: list[str] = Field(default_factory=list, max_length=40)
    parameters: dict[str, Any] = Field(default_factory=dict)


class ChartRequest(BaseModel):
    version_id: str | None = None
    chart_type: str
    x: str | None = None
    y: str | None = None
    color: str | None = None
    columns: list[str] = Field(default_factory=list, max_length=25)
    aggregation: str = "mean"
    bins: int = Field(default=20, ge=4, le=80)
    title: str = Field(default="", max_length=120)
    x_label: str = Field(default="", max_length=80)
    y_label: str = Field(default="", max_length=80)
    show_legend: bool = True
    theme: str = "dark"
    filters: list[dict[str, Any]] = Field(default_factory=list, max_length=12)
    kpis: list[dict[str, Any]] = Field(default_factory=list, max_length=8)


@lru_cache(maxsize=1)
def _plotly_bundle() -> bytes:
    from plotly.offline import get_plotlyjs

    return get_plotlyjs().encode("utf-8")


@router.get("/assets/plotly.js")
def read_plotly_js():
    return Response(
        content=_plotly_bundle(),
        media_type="application/javascript; charset=utf-8",
        headers={"Cache-Control": "public, max-age=86400"},
    )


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


@router.post("/api/datasets/{dataset_id}/charts")
def render_chart(dataset_id: str, payload: ChartRequest):
    _, get_dataset, read_version = _services()
    get_dataset(dataset_id)
    version, _, frame = read_version(dataset_id, payload.version_id)
    try:
        filtered, filter_warnings = apply_filters(frame, payload.filters)
        kpis = calculate_kpis(filtered, payload.kpis)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    response = {
        "version_id": version["id"],
        "filtered_rows": int(len(filtered)),
        "total_rows": int(len(frame)),
        "sample": records_for_json(filtered),
        "kpis": kpis,
        "warnings": filter_warnings,
        "correlations": (
            filtered.select_dtypes(include=["number"]).corr().round(3).fillna(0).to_dict()
            if not filtered.empty else {}
        ),
    }
    if filtered.empty:
        response["empty_message"] = "No rows match the selected filters. Adjust or clear the filters."
        response["figure"] = None
        response["summary"] = {"chart_type": payload.chart_type, "rows": 0}
        return response
    try:
        result = build_chart(filtered, payload.model_dump())
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    response.update(result)
    response["warnings"] = filter_warnings + response.get("warnings", [])
    return response


class FilteredExportRequest(BaseModel):
    version_id: str | None = None
    filters: list[dict[str, Any]] = Field(default_factory=list, max_length=12)


@router.post("/api/datasets/{dataset_id}/filtered-export")
def export_filtered_dataset(dataset_id: str, payload: FilteredExportRequest):
    _, get_dataset, read_version = _services()
    dataset, _ = get_dataset(dataset_id)
    version, _, frame = read_version(dataset_id, payload.version_id)
    try:
        filtered, _ = apply_filters(frame, payload.filters)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    for column in filtered.select_dtypes(include=["object", "string"]).columns:
        filtered[column] = filtered[column].map(
            lambda value: "'" + value
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
            else value
        )
    content = filtered.to_csv(index=False).encode("utf-8-sig")
    stem = "".join(char for char in dataset["name"] if char.isalnum() or char in "-_ ").strip() or "dataset"
    filename = f"{stem}_filtered_v{version['number']}.csv"
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/api/dashboards", status_code=201)
def save_dashboard(payload: DashboardSave):
    database, get_dataset, _ = _services()
    clean_name = " ".join(payload.name.strip().split())
    if not clean_name:
        raise HTTPException(422, "Enter a dashboard name.")
    require_project_owner(payload.project_id)
    dataset_id = payload.config.get("dataset_id")
    if dataset_id:
        _check_dataset_project(payload.project_id, dataset_id, get_dataset)
    chart_config = payload.config.get("chart_config")
    if not isinstance(chart_config, dict):
        raise HTTPException(422, "A valid chart configuration is required.")
    panel = {
        "dataset_id": dataset_id,
        "version_id": payload.config.get("version_id"),
        "chart_config": chart_config,
        "filters": payload.config.get("filters", []),
        "kpis": payload.config.get("kpis", []),
    }
    if not dataset_id:
        raise HTTPException(422, "Select a dataset before saving a chart.")

    stamp = _timestamp()
    with database() as connection:
        row = connection.execute(
            "SELECT * FROM dashboards WHERE project_id=? AND name=? ORDER BY updated_at DESC LIMIT 1",
            (payload.project_id, clean_name),
        ).fetchone()
        if row is None:
            dashboard_id = str(uuid.uuid4())
            config = {"charts": [panel]}
            config_text = json.dumps(config, ensure_ascii=False)
            if len(config_text.encode("utf-8")) > 100_000:
                raise HTTPException(413, "Dashboard configuration exceeds the 100 KB limit.")
            connection.execute(
                "INSERT INTO dashboards(id,project_id,name,config_json,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                (dashboard_id, payload.project_id, clean_name, config_text, stamp, stamp),
            )
            created_at = stamp
        else:
            dashboard_id = row["id"]
            config = _dashboard_config(row)
            config["charts"].append(panel)
            config_text = json.dumps(config, ensure_ascii=False)
            if len(config_text.encode("utf-8")) > 100_000:
                raise HTTPException(413, "Dashboard configuration exceeds the 100 KB limit.")
            connection.execute(
                "UPDATE dashboards SET config_json=?,updated_at=? WHERE id=?",
                (config_text, stamp, dashboard_id),
            )
            created_at = row["created_at"]
    return {"id": dashboard_id, "project_id": payload.project_id, "name": clean_name,
            "created_at": created_at, "panel_count": len(config["charts"])}


@router.get("/api/projects/{project_id}/dashboards")
def list_dashboards(project_id: str):
    database, _, _ = _services()
    require_project_owner(project_id)
    with database() as connection:
        rows = connection.execute(
            "SELECT * FROM dashboards WHERE project_id=? ORDER BY updated_at DESC",
            (project_id,),
        ).fetchall()
    return [{**dict(row), "config": _dashboard_config(row)} for row in rows]


@router.get("/api/dashboards/{dashboard_id}")
def read_dashboard(dashboard_id: str):
    database, _, _ = _services()
    row = _owned_dashboard(database, dashboard_id)
    return {**dict(row), "config": _dashboard_config(row)}


@router.delete("/api/dashboards/{dashboard_id}")
def delete_dashboard(dashboard_id: str, confirm_name: str):
    database, _, _ = _services()
    row = _owned_dashboard(database, dashboard_id)
    if row["name"] != confirm_name:
        raise HTTPException(409, "Type the dashboard name to confirm deletion.")
    with database() as connection:
        connection.execute("DELETE FROM dashboards WHERE id=?", (dashboard_id,))
    return {"deleted": True}


@router.patch("/api/dashboards/{dashboard_id}/charts/{chart_index}")
def update_dashboard_chart(dashboard_id: str, chart_index: int, payload: DashboardChartUpdate):
    database, get_dataset, _ = _services()
    row = _owned_dashboard(database, dashboard_id)
    _check_dataset_project(row["project_id"], payload.dataset_id, get_dataset)
    config = _dashboard_config(row)
    if chart_index < 0 or chart_index >= len(config["charts"]):
        raise HTTPException(404, "Dashboard chart not found.")
    config["charts"][chart_index] = payload.model_dump()
    config_text = json.dumps(config, ensure_ascii=False)
    if len(config_text.encode("utf-8")) > 100_000:
        raise HTTPException(413, "Dashboard configuration exceeds the 100 KB limit.")
    with database() as connection:
        connection.execute("UPDATE dashboards SET config_json=?,updated_at=? WHERE id=?",
                           (config_text, _timestamp(), dashboard_id))
    return {"updated": True, "panel_count": len(config["charts"])}


@router.delete("/api/dashboards/{dashboard_id}/charts/{chart_index}")
def remove_dashboard_chart(dashboard_id: str, chart_index: int):
    database, _, _ = _services()
    row = _owned_dashboard(database, dashboard_id)
    config = _dashboard_config(row)
    if chart_index < 0 or chart_index >= len(config["charts"]):
        raise HTTPException(404, "Dashboard chart not found.")
    config["charts"].pop(chart_index)
    with database() as connection:
        connection.execute("UPDATE dashboards SET config_json=?,updated_at=? WHERE id=?",
                           (json.dumps(config, ensure_ascii=False), _timestamp(), dashboard_id))
    return {"removed": True, "panel_count": len(config["charts"])}


@router.put("/api/dashboards/{dashboard_id}/charts/order")
def reorder_dashboard_charts(dashboard_id: str, payload: DashboardChartOrder):
    database, _, _ = _services()
    row = _owned_dashboard(database, dashboard_id)
    config = _dashboard_config(row)
    count = len(config["charts"])
    if sorted(payload.order) != list(range(count)):
        raise HTTPException(422, "Chart order must include each panel exactly once.")
    config["charts"] = [config["charts"][index] for index in payload.order]
    with database() as connection:
        connection.execute("UPDATE dashboards SET config_json=?,updated_at=? WHERE id=?",
                           (json.dumps(config, ensure_ascii=False), _timestamp(), dashboard_id))
    return {"reordered": True}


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
    require_project_owner(project_id)
    with database() as connection:
        rows = connection.execute(
            "SELECT * FROM analysis_runs WHERE project_id=? ORDER BY created_at DESC LIMIT 100",
            (project_id,),
        ).fetchall()
    return [{**dict(row), "result": json.loads(row["result_json"])} for row in rows]
