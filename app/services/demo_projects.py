"""Expose read-only packaged demonstrations and create copies on demand."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from app.services.analysis import run_advanced_analysis
from app.services.preparation import apply_pipeline, quality_report
from app.services.schema_utils import build_schema

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEMO_DEFINITIONS = (
    {
        "key": "retail-sales",
        "project_name": "Demo - Retail Sales",
        "description": "Explore the sales patterns, category mix, and data quality in this packaged sample.",
        "dataset_file": "retail_sales.csv",
        "dataset_name": "Retail Sales",
        "chart_title": "Sales by category",
        "category_column": "category",
        "value_column": "sales",
        "date_column": "order_date",
        "second_value_column": "quantity",
        "report_name": "Retail Sales Overview",
    },
    {
        "key": "student-performance",
        "project_name": "Demo - Student Performance",
        "description": "Explore exam outcomes, attendance, and data quality in this packaged sample.",
        "dataset_file": "student_performance.csv",
        "dataset_name": "Student Performance",
        "chart_title": "Average exam score by program",
        "category_column": "program",
        "value_column": "exam_score",
        "date_column": "enrollment_date",
        "second_value_column": "attendance_pct",
        "report_name": "Student Performance Overview",
    },
    {
        "key": "industrial-sensors",
        "project_name": "Demo - Industrial Sensors",
        "description": "Explore sensor readings, site differences, and outliers in this packaged sample.",
        "dataset_file": "industrial_sensors.csv",
        "dataset_name": "Industrial Sensors",
        "chart_title": "Average temperature by site",
        "category_column": "site",
        "value_column": "temperature_c",
        "date_column": "timestamp",
        "second_value_column": "vibration_mm_s",
        "report_name": "Industrial Sensors Overview",
    },
)


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _existing_demo(database: Callable, owner_id: str, key: str) -> bool:
    with database() as connection:
        return connection.execute(
            "SELECT 1 FROM demo_project_instances WHERE owner_id=? AND demo_key=?",
            (owner_id, key),
        ).fetchone() is not None


def _create_demo(
    definition: dict[str, str],
    *,
    owner_id: str,
    database: Callable,
    projects_root: Path,
    make_project: Callable[[str, str], dict[str, Any]],
    parse_upload: Callable,
) -> None:
    source_path = PROJECT_ROOT / "examples" / "datasets" / definition["dataset_file"]
    source_bytes = source_path.read_bytes()
    frame, _, _ = parse_upload(source_path.name, source_bytes)
    if frame.empty or not len(frame.columns):
        raise ValueError(f"Demo dataset '{source_path.name}' has no usable data.")

    missing_columns = [
        column for column in frame.columns if frame[column].isna().any()
    ]
    numeric_missing = next(
        (
            str(column)
            for column in missing_columns
            if pd.api.types.is_numeric_dtype(frame[column])
        ),
        None,
    )
    categorical_missing = next(
        (
            str(column)
            for column in missing_columns
            if not pd.api.types.is_numeric_dtype(frame[column])
        ),
        None,
    )
    operations: list[dict[str, Any]] = []
    if numeric_missing:
        operations.append(
            {
                "operation": "fill_missing",
                "params": {"column": numeric_missing, "strategy": "median"},
            }
        )
    elif categorical_missing:
        operations.append(
            {
                "operation": "fill_missing",
                "params": {"column": categorical_missing, "strategy": "mode"},
            }
        )
    operations.append(
        {"operation": "drop_duplicates", "params": {"keep": "first"}}
    )

    before_quality = quality_report(frame)
    prepared, fitted_operations = apply_pipeline(frame, operations)
    project = make_project(definition["project_name"], definition["description"])
    project_id = project["id"]
    project_root: Path | None = None

    try:
        with database() as connection:
            row = connection.execute(
                "SELECT folder_name FROM projects WHERE id=? AND owner_id=?",
                (project_id, owner_id),
            ).fetchone()
            if row is None:
                raise RuntimeError("The demo project was not created for its owner.")
            project_root = projects_root / row["folder_name"]

        dataset_id = str(uuid.uuid4())
        original_version_id = str(uuid.uuid4())
        processed_version_id = str(uuid.uuid4())
        preparation_run_id = str(uuid.uuid4())
        version_root = project_root / "datasets" / dataset_id / "versions"
        original_dir = version_root / "v0001"
        processed_dir = version_root / "v0002"
        original_dir.mkdir(parents=True, exist_ok=False)
        processed_dir.mkdir(parents=True, exist_ok=False)

        original_artifact = original_dir / "source.csv"
        original_artifact.write_bytes(source_bytes)
        processed_artifact = processed_dir / "data.csv"
        prepared.to_csv(processed_artifact, index=False)
        original_hash = _sha256(original_artifact)
        processed_hash = _sha256(processed_artifact)
        original_schema = build_schema(frame)
        processed_schema = build_schema(prepared)
        original_schema_json = json.dumps(original_schema, ensure_ascii=False)
        processed_schema_json = json.dumps(processed_schema, ensure_ascii=False)
        stamp = _stamp()
        numeric_features = list(
            prepared.select_dtypes(include=["number"]).columns
        )[:40]
        if not numeric_features:
            raise ValueError(
                f"Demo dataset '{source_path.name}' has no numeric features for analytics."
            )

        analytics_records = []
        for method in ("correlation", "pca", "kmeans", "outliers"):
            result = run_advanced_analysis(
                prepared,
                method,
                numeric_features,
                {"components": 2, "clusters": 3},
            )
            result.update(
                {
                    "id": str(uuid.uuid4()),
                    "project_id": project_id,
                    "dataset_id": dataset_id,
                    "version_id": processed_version_id,
                    "checksum": processed_hash,
                    "created_at": stamp,
                }
            )
            analytics_records.append((method, result))

        charts = [
            {
                "dataset_id": dataset_id,
                "version_id": processed_version_id,
                "chart_config": {
                    "chart_type": "bar",
                    "x": definition["category_column"],
                    "y": definition["value_column"],
                    "aggregation": "mean"
                    if definition["key"] == "student-performance"
                    else "sum",
                    "title": definition["chart_title"],
                    "theme": "dark",
                    "show_legend": True,
                },
                "filters": [],
                "kpis": [
                    {
                        "column": definition["value_column"],
                        "aggregation": "mean"
                        if definition["key"] == "student-performance"
                        else "sum",
                        "label": f"Selected metric: {definition['value_column']}",
                    },
                    {
                        "column": None,
                        "aggregation": "count",
                        "label": "Row count",
                    },
                ],
            },
            {
                "dataset_id": dataset_id,
                "version_id": processed_version_id,
                "chart_config": {
                    "chart_type": "line",
                    "x": definition["date_column"],
                    "y": definition["second_value_column"],
                    "aggregation": "mean",
                    "title": f"{definition['second_value_column']} over time",
                    "theme": "dark",
                    "show_legend": True,
                },
                "filters": [],
                "kpis": [],
            },
        ]
        dashboard_id = str(uuid.uuid4())
        dashboard_config = json.dumps({"charts": charts}, ensure_ascii=False)
        after_quality = quality_report(prepared)
        operations_json = json.dumps(operations, ensure_ascii=False, default=str)
        fitted_json = json.dumps(
            fitted_operations, ensure_ascii=False, default=str
        )
        metrics_json = json.dumps(
            {"before": before_quality, "after": after_quality},
            ensure_ascii=False,
            default=str,
        )

        with database() as connection:
            connection.execute(
                """INSERT INTO datasets(
                    id,project_id,name,original_filename,format,imported_at,updated_at,
                    active_version_id,row_count,column_count,schema_json,status
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    dataset_id,
                    project_id,
                    definition["dataset_name"],
                    source_path.name,
                    "CSV",
                    stamp,
                    stamp,
                    processed_version_id,
                    len(prepared),
                    len(prepared.columns),
                    processed_schema_json,
                    "ready",
                ),
            )
            for version in (
                {
                    "id": original_version_id,
                    "number": 1,
                    "label": "v1 · Original",
                    "kind": "original",
                    "parent_id": None,
                    "path": original_artifact,
                    "sha256": original_hash,
                    "frame": frame,
                    "schema_json": original_schema_json,
                    "description": f"Packaged demonstration source: {source_path.name}",
                },
                {
                    "id": processed_version_id,
                    "number": 2,
                    "label": "v2 · Processed",
                    "kind": "processed",
                    "parent_id": original_version_id,
                    "path": processed_artifact,
                    "sha256": processed_hash,
                    "frame": prepared,
                    "schema_json": processed_schema_json,
                    "description": "Preconfigured demo: fill missing values and remove duplicate rows.",
                },
            ):
                connection.execute(
                    """INSERT INTO versions(
                        id,dataset_id,number,label,kind,parent_id,relative_path,sha256,
                        row_count,column_count,schema_json,created_at,description
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        version["id"],
                        dataset_id,
                        version["number"],
                        version["label"],
                        version["kind"],
                        version["parent_id"],
                        version["path"].relative_to(project_root).as_posix(),
                        version["sha256"],
                        len(version["frame"]),
                        len(version["frame"].columns),
                        version["schema_json"],
                        stamp,
                        version["description"],
                    ),
                )
            connection.execute(
                """INSERT INTO preparation_runs(
                    id,project_id,dataset_id,input_version_id,output_version_id,
                    operations_json,fitted_json,metrics_json,status,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    preparation_run_id,
                    project_id,
                    dataset_id,
                    original_version_id,
                    processed_version_id,
                    operations_json,
                    fitted_json,
                    metrics_json,
                    "completed",
                    stamp,
                ),
            )
            connection.execute(
                """INSERT INTO dashboards(
                    id,project_id,name,config_json,created_at,updated_at
                ) VALUES(?,?,?,?,?,?)""",
                (
                    dashboard_id,
                    project_id,
                    definition["report_name"],
                    dashboard_config,
                    stamp,
                    stamp,
                ),
            )
            for method, result in analytics_records:
                connection.execute(
                    """INSERT INTO analysis_runs(
                        id,project_id,dataset_id,version_id,kind,result_json,created_at
                    ) VALUES(?,?,?,?,?,?,?)""",
                    (
                        result["id"],
                        project_id,
                        dataset_id,
                        processed_version_id,
                        method,
                        json.dumps(result, ensure_ascii=False),
                        stamp,
                    ),
                )
            connection.execute(
                """INSERT INTO demo_project_instances(owner_id,demo_key,project_id)
                VALUES(?,?,?)""",
                (owner_id, definition["key"], project_id),
            )
            connection.execute(
                "UPDATE projects SET updated_at=? WHERE id=?",
                (stamp, project_id),
            )
    except Exception:
        if project_root is None:
            with database() as connection:
                row = connection.execute(
                    "SELECT folder_name FROM projects WHERE id=?",
                    (project_id,),
                ).fetchone()
                if row is not None:
                    project_root = projects_root / row["folder_name"]
        with database() as connection:
            connection.execute("DELETE FROM projects WHERE id=?", (project_id,))
        if project_root is not None:
            shutil.rmtree(project_root, ignore_errors=True)
        raise


def initialize_demo_projects(
    owner_id: str,
    *,
    database: Callable,
    projects_root: Path,
    make_project: Callable[[str, str], dict[str, Any]],
    parse_upload: Callable,
) -> list[dict[str, Any]]:
    if not owner_id.strip():
        raise ValueError("An account owner is required to initialize demo projects.")

    for definition in DEMO_DEFINITIONS:
        if not _existing_demo(database, owner_id, definition["key"]):
            _create_demo(
                definition,
                owner_id=owner_id,
                database=database,
                projects_root=projects_root,
                make_project=make_project,
                parse_upload=parse_upload,
            )

    with database() as connection:
        rows = connection.execute(
            """SELECT p.id AS project_id,p.name AS project_name,p.description,
                d.id AS dataset_id,d.name AS dataset_name,d.row_count,d.column_count,
                (SELECT COUNT(*) FROM versions v WHERE v.dataset_id=d.id) AS version_count,
                (SELECT COUNT(*) FROM dashboards b WHERE b.project_id=p.id) AS dashboard_count,
                (SELECT COUNT(*) FROM analysis_runs a WHERE a.project_id=p.id) AS analysis_count
            FROM demo_project_instances i
            JOIN projects p ON p.id=i.project_id
            JOIN datasets d ON d.project_id=p.id AND d.status='ready'
            WHERE i.owner_id=?
            ORDER BY CASE i.demo_key
                WHEN 'retail-sales' THEN 1
                WHEN 'student-performance' THEN 2
                ELSE 3
            END""",
            (owner_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def _definition_for_key(demo_key: str) -> dict[str, str]:
    definition = next((item for item in DEMO_DEFINITIONS if item["key"] == demo_key), None)
    if definition is None:
        raise KeyError("Sample project not found.")
    return definition


def _demo_frames(definition: dict[str, str], parse_upload: Callable):
    source_path = PROJECT_ROOT / "examples" / "datasets" / definition["dataset_file"]
    frame, _, _ = parse_upload(source_path.name, source_path.read_bytes())
    if frame.empty or not len(frame.columns):
        raise ValueError(f"Demo dataset '{source_path.name}' has no usable data.")

    missing_columns = [column for column in frame.columns if frame[column].isna().any()]
    numeric_missing = next(
        (str(column) for column in missing_columns if pd.api.types.is_numeric_dtype(frame[column])),
        None,
    )
    categorical_missing = next(
        (str(column) for column in missing_columns if not pd.api.types.is_numeric_dtype(frame[column])),
        None,
    )
    operations: list[dict[str, Any]] = []
    if numeric_missing:
        operations.append({"operation": "fill_missing", "params": {"column": numeric_missing, "strategy": "median"}})
    elif categorical_missing:
        operations.append({"operation": "fill_missing", "params": {"column": categorical_missing, "strategy": "mode"}})
    operations.append({"operation": "drop_duplicates", "params": {"keep": "first"}})
    prepared, _ = apply_pipeline(frame, operations)
    return frame, prepared


def list_demo_catalog(parse_upload: Callable) -> list[dict[str, Any]]:
    """Return packaged sample metadata without creating user-owned project files."""
    catalog = []
    for definition in DEMO_DEFINITIONS:
        original, _ = _demo_frames(definition, parse_upload)
        catalog.append({
            "key": definition["key"],
            "project_name": definition["project_name"].removeprefix("Demo - "),
            "description": definition["description"],
            "dataset_name": definition["dataset_name"],
            "row_count": int(len(original)),
            "column_count": int(len(original.columns)),
            "version_count": 2,
            "dashboard_count": 1,
            "analysis_count": 4,
        })
    return catalog


def read_demo_preview(demo_key: str, parse_upload: Callable) -> dict[str, Any]:
    """Read original and preconfigured prepared sample summaries, without persisting them."""
    from app.services.preparation import quality_report
    from app.services.schema_utils import build_schema

    definition = _definition_for_key(demo_key)
    original, prepared = _demo_frames(definition, parse_upload)

    def serialize_frame(frame: pd.DataFrame) -> dict[str, Any]:
        sample_frame = frame.head(10).astype(object).where(pd.notna(frame.head(10)), None)
        sample = json.loads(json.dumps(sample_frame.to_dict(orient="records"), default=str))
        quality = quality_report(frame)
        return {
            "rows": int(len(frame)),
            "columns": int(len(frame.columns)),
            "schema": build_schema(frame),
            "quality": quality,
            "sample": sample,
        }

    return {
        "key": definition["key"],
        "project_name": definition["project_name"].removeprefix("Demo - "),
        "description": definition["description"],
        "dataset_name": definition["dataset_name"],
        "original": serialize_frame(original),
        "prepared": serialize_frame(prepared),
    }


def _owned_demo_summary(database: Callable, owner_id: str, demo_key: str) -> dict[str, Any] | None:
    with database() as connection:
        row = connection.execute(
            """SELECT p.id AS project_id,p.name AS project_name,p.description,
                d.id AS dataset_id,d.name AS dataset_name,d.row_count,d.column_count,
                (SELECT COUNT(*) FROM versions v WHERE v.dataset_id=d.id) AS version_count,
                (SELECT COUNT(*) FROM dashboards b WHERE b.project_id=p.id) AS dashboard_count,
                (SELECT COUNT(*) FROM analysis_runs a WHERE a.project_id=p.id) AS analysis_count
            FROM demo_project_instances i
            JOIN projects p ON p.id=i.project_id
            JOIN datasets d ON d.project_id=p.id AND d.status='ready'
            WHERE i.owner_id=? AND i.demo_key=?
            ORDER BY d.imported_at LIMIT 1""",
            (owner_id, demo_key),
        ).fetchone()
    return dict(row) if row else None


def copy_demo_project(
    demo_key: str,
    owner_id: str,
    *,
    database: Callable,
    projects_root: Path,
    make_project: Callable[[str, str], dict[str, Any]],
    parse_upload: Callable,
) -> dict[str, Any]:
    """Add one editable copy to an account's Project Hub, idempotently."""
    if not owner_id.strip():
        raise ValueError("An account owner is required to copy a sample project.")
    definition = _definition_for_key(demo_key)
    existing = _owned_demo_summary(database, owner_id, demo_key)
    if existing:
        return existing
    _create_demo(
        definition,
        owner_id=owner_id,
        database=database,
        projects_root=projects_root,
        make_project=make_project,
        parse_upload=parse_upload,
    )
    copied = _owned_demo_summary(database, owner_id, demo_key)
    if copied is None:
        raise RuntimeError("The editable sample copy was not created.")
    return copied
