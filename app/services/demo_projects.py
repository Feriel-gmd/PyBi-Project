"""Expose read-only packaged demonstrations and create copies on demand."""

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from app.services.analysis import run_advanced_analysis
from app.services.model_training import train_model
from app.services.preparation import apply_pipeline, quality_report
from app.services.schema_utils import build_schema

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEMO_DEFINITIONS = (
    {
        "key": "retail-sales",
        "project_name": "Demo - Retail & Customer Analytics",
        "description": "Explore the original Olist order, customer, product, seller, payment, and review tables. Child tables have different grains; aggregate them before joining to order-level data.",
        "dataset_file": "olist_order_items_dataset.csv",
        "dataset_name": "Order Items",
        "analytics_columns": ["price", "freight_value"],
        "datasets": [
            {"dataset_file": "olist_orders_dataset.csv", "dataset_name": "Orders"},
            {"dataset_file": "olist_customers_dataset.csv", "dataset_name": "Customers"},
            {"dataset_file": "olist_order_payments_dataset.csv", "dataset_name": "Order Payments"},
            {"dataset_file": "olist_order_reviews_dataset.csv", "dataset_name": "Order Reviews"},
            {"dataset_file": "olist_products_dataset.csv", "dataset_name": "Products"},
            {"dataset_file": "olist_sellers_dataset.csv", "dataset_name": "Sellers"},
            {"dataset_file": "product_category_name_translation.csv", "dataset_name": "Category Translation"},
        ],
        "charts": [
            {
                "dataset_file": "olist_order_items_dataset.csv",
                "chart_config": {
                    "chart_type": "bar", "x": "seller_id", "y": "price",
                    "aggregation": "sum", "title": "Gross item value by seller",
                    "theme": "dark", "show_legend": True,
                },
                "kpis": [{"column": "price", "aggregation": "sum", "label": "Item value (BRL)"}],
            },
            {
                "dataset_file": "olist_orders_dataset.csv",
                "chart_config": {
                    "chart_type": "line", "x": "order_purchase_timestamp",
                    "aggregation": "count", "title": "Orders over time",
                    "theme": "dark", "show_legend": False,
                },
                "kpis": [{"column": None, "aggregation": "count", "label": "Orders"}],
            },
            {
                "dataset_file": "olist_order_payments_dataset.csv",
                "chart_config": {
                    "chart_type": "donut", "x": "payment_type", "y": "payment_value",
                    "aggregation": "sum", "title": "Payment value by method (BRL)",
                    "theme": "dark", "show_legend": False,
                },
                "kpis": [{"column": "payment_value", "aggregation": "sum", "label": "Payment value (BRL)"}],
            },
            {
                "dataset_file": "olist_order_reviews_dataset.csv",
                "chart_config": {
                    "chart_type": "histogram", "x": "review_score", "bins": 5,
                    "title": "Review score distribution",
                    "theme": "dark", "show_legend": False,
                },
                "kpis": [{"column": "review_score", "aggregation": "mean", "label": "Average review score"}],
            },
        ],
        "report_name": "Retail & Customer Analytics",
        "experiments": [
            {
                "name": "Freight Cost Baseline",
                "task": "regression",
                "target": "freight_value",
                "features": ["price", "order_item_id"],
                "algorithm": "linear_regression",
            },
        ],
    },
    {
        "key": "student-performance",
        "project_name": "Demo - Bank Marketing Prediction",
        "description": "Predict term-deposit subscriptions from the original UCI Bank Marketing campaign data. The configured pre-call experiments exclude duration and campaign because those values are only known during or after contacts.",
        "dataset_file": "bank-additional-full.csv",
        "dataset_name": "Bank Marketing",
        "analytics_columns": ["age", "emp.var.rate", "cons.price.idx", "cons.conf.idx", "euribor3m", "nr.employed"],
        "datasets": [],
        "charts": [
            {
                "dataset_file": "bank-additional-full.csv",
                "chart_config": {
                    "chart_type": "donut", "x": "y",
                    "aggregation": "count", "title": "Term-deposit outcome share",
                    "theme": "dark", "show_legend": True,
                },
                "kpis": [{"column": None, "aggregation": "count", "label": "Campaign contacts"}],
            },
            {
                "dataset_file": "bank-additional-full.csv",
                "chart_config": {
                    "chart_type": "bar", "x": "month", "color": "y",
                    "aggregation": "count", "title": "Subscriptions by contact month",
                    "theme": "dark", "show_legend": True,
                },
                "kpis": [{"column": None, "aggregation": "count", "label": "Campaign contacts"}],
            },
            {
                "dataset_file": "bank-additional-full.csv",
                "chart_config": {
                    "chart_type": "histogram", "x": "age", "bins": 20,
                    "title": "Age distribution of contacted clients",
                    "theme": "dark", "show_legend": False,
                },
                "kpis": [{"column": "age", "aggregation": "mean", "label": "Mean client age"}],
            },
        ],
        "report_name": "Bank Marketing Evaluation",
        "experiments": [
            {
                "name": "Bank Subscription · Logistic Regression",
                "task": "classification",
                "target": "y",
                "features": ["age", "job", "marital", "education", "default", "housing", "loan", "contact", "month", "day_of_week", "pdays", "previous", "poutcome", "emp.var.rate", "cons.price.idx", "cons.conf.idx", "euribor3m", "nr.employed"],
                "algorithm": "logistic_regression",
            },
            {
                "name": "Bank Subscription · Random Forest",
                "task": "classification",
                "target": "y",
                "features": ["age", "job", "marital", "education", "default", "housing", "loan", "contact", "month", "day_of_week", "pdays", "previous", "poutcome", "emp.var.rate", "cons.price.idx", "cons.conf.idx", "euribor3m", "nr.employed"],
                "algorithm": "random_forest",
            },
        ],
    },
    {
        "key": "industrial-sensors",
        "project_name": "Demo - Manufacturing & Predictive Maintenance",
        "description": "Explore the UCI AI4I 2020 synthetic industrial dataset. Failure-mode labels are outcomes and are excluded from the configured machine-failure predictors.",
        "dataset_file": "ai4i2020.csv",
        "dataset_name": "AI4I Predictive Maintenance",
        "analytics_columns": ["Air temperature [K]", "Process temperature [K]", "Rotational speed [rpm]", "Torque [Nm]", "Tool wear [min]"],
        "datasets": [],
        "charts": [
            {
                "dataset_file": "ai4i2020.csv",
                "chart_config": {
                    "chart_type": "scatter", "x": "Rotational speed [rpm]",
                    "y": "Torque [Nm]", "color": "Machine failure",
                    "title": "Torque and speed by failure outcome",
                    "theme": "dark", "show_legend": True,
                },
                "kpis": [{"column": "Machine failure", "aggregation": "mean", "label": "Failure rate"}],
            },
            {
                "dataset_file": "ai4i2020.csv",
                "chart_config": {
                    "chart_type": "box", "x": "Type", "y": "Tool wear [min]",
                    "title": "Tool wear by product quality variant",
                    "theme": "dark", "show_legend": False,
                },
                "kpis": [{"column": "Tool wear [min]", "aggregation": "mean", "label": "Mean tool wear (min)"}],
            },
            {
                "dataset_file": "ai4i2020.csv",
                "chart_config": {
                    "chart_type": "heatmap",
                    "columns": ["Air temperature [K]", "Process temperature [K]", "Rotational speed [rpm]", "Torque [Nm]", "Tool wear [min]"],
                    "title": "Operating measurement correlations",
                    "theme": "dark", "show_legend": False,
                },
                "kpis": [],
            },
            {
                "dataset_file": "ai4i2020.csv",
                "chart_config": {
                    "chart_type": "histogram", "x": "Tool wear [min]", "bins": 24,
                    "title": "Tool wear distribution",
                    "theme": "dark", "show_legend": False,
                },
                "kpis": [{"column": "Tool wear [min]", "aggregation": "mean", "label": "Mean tool wear (min)"}],
            },
        ],
        "report_name": "Manufacturing & Predictive Maintenance",
        "experiments": [
            {
                "name": "Machine Failure · Decision Tree",
                "task": "classification",
                "target": "Machine failure",
                "features": ["Type", "Air temperature [K]", "Process temperature [K]", "Rotational speed [rpm]", "Torque [Nm]", "Tool wear [min]"],
                "algorithm": "decision_tree",
            },
            {
                "name": "Machine Failure · Random Forest",
                "task": "classification",
                "target": "Machine failure",
                "features": ["Type", "Air temperature [K]", "Process temperature [K]", "Rotational speed [rpm]", "Torque [Nm]", "Tool wear [min]"],
                "algorithm": "random_forest",
            },
        ],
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


def _save_demo_experiments(
    definition: dict[str, Any],
    *,
    owner_id: str,
    project_id: str,
    project_root: Path,
    database: Callable,
    dataset: dict[str, Any],
) -> int:
    """Train and persist reproducible showcase runs for an editable sample copy."""
    del owner_id  # Project ownership is established when the containing project is created.
    saved = 0
    for configuration in definition.get("experiments", []):
        features = list(configuration["features"])
        model, metrics = train_model(
            dataset["frame"],
            task=configuration["task"],
            target=configuration["target"],
            features=features,
            algorithm=configuration["algorithm"],
            test_size=0.2,
            cross_validation_folds=0,
        )
        run_id = str(uuid.uuid4())
        created_at = _stamp()
        artifact_dir = project_root / "models" / run_id
        artifact_dir.mkdir(parents=True, exist_ok=False)
        artifact = artifact_dir / "model.joblib"
        try:
            import joblib

            joblib.dump(model, artifact)
            relative_path = artifact.relative_to(project_root).as_posix()
            artifact_hash = _sha256(artifact)
            result = {
                **metrics,
                "id": run_id,
                "name": configuration["name"],
                "project_id": project_id,
                "dataset_id": dataset["id"],
                "version_id": dataset["version_id"],
                "dataset_checksum": dataset["checksum"],
                "task": configuration["task"],
                "algorithm": configuration["algorithm"],
                "target": configuration["target"],
                "features": features,
                "test_size": 0.2,
                "cross_validation_folds": 0,
                "model_checksum": artifact_hash,
                "created_at": created_at,
            }
            with database() as connection:
                connection.execute(
                    """INSERT INTO ml_runs(
                        id,project_id,dataset_id,version_id,name,task,algorithm,target,
                        features_json,metrics_json,artifact_path,artifact_sha256,artifact_status,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        run_id, project_id, dataset["id"], dataset["version_id"],
                        configuration["name"], configuration["task"],
                        configuration["algorithm"], configuration["target"],
                        json.dumps(features), json.dumps(result, ensure_ascii=False),
                        relative_path, artifact_hash, "trusted", created_at,
                    ),
                )
        except Exception:
            shutil.rmtree(artifact_dir, ignore_errors=True)
            raise
        saved += 1
    return saved


def _create_demo(
    definition: dict[str, Any],
    *,
    owner_id: str,
    database: Callable,
    projects_root: Path,
    make_project: Callable[[str, str], dict[str, Any]],
    parse_upload: Callable,
) -> None:
    dataset_definitions = [
        {"dataset_file": definition["dataset_file"], "dataset_name": definition["dataset_name"]},
        *definition.get("datasets", []),
    ]
    dataset_records: dict[str, dict[str, Any]] = {}
    stamp = _stamp()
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

        for dataset_definition in dataset_definitions:
            source_path = PROJECT_ROOT / "examples" / "datasets" / dataset_definition["dataset_file"]
            source_bytes = source_path.read_bytes()
            frame, _, _ = parse_upload(source_path.name, source_bytes)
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
                operations.append({
                    "operation": "fill_missing",
                    "params": {"column": numeric_missing, "strategy": "median"},
                })
            elif categorical_missing:
                operations.append({
                    "operation": "fill_missing",
                    "params": {"column": categorical_missing, "strategy": "mode"},
                })
            operations.append({"operation": "drop_duplicates", "params": {"keep": "first"}})

            before_quality = quality_report(frame)
            prepared, fitted_operations = apply_pipeline(frame, operations)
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
            original_schema_json = json.dumps(build_schema(frame), ensure_ascii=False)
            processed_schema_json = json.dumps(build_schema(prepared), ensure_ascii=False)
            operations_json = json.dumps(operations, ensure_ascii=False, default=str)
            fitted_json = json.dumps(fitted_operations, ensure_ascii=False, default=str)
            metrics_json = json.dumps(
                {"before": before_quality, "after": quality_report(prepared)},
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
                        dataset_id, project_id, dataset_definition["dataset_name"],
                        source_path.name, "CSV", stamp, stamp, processed_version_id,
                        len(prepared), len(prepared.columns), processed_schema_json, "ready",
                    ),
                )
                for version in (
                    {
                        "id": original_version_id, "number": 1, "label": "v1 · Original",
                        "kind": "original", "parent_id": None, "path": original_artifact,
                        "sha256": original_hash, "frame": frame, "schema_json": original_schema_json,
                        "description": f"Packaged demonstration source: {source_path.name}",
                    },
                    {
                        "id": processed_version_id, "number": 2, "label": "v2 · Processed",
                        "kind": "processed", "parent_id": original_version_id, "path": processed_artifact,
                        "sha256": processed_hash, "frame": prepared, "schema_json": processed_schema_json,
                        "description": "Preconfigured demo: impute one missing field and remove exact duplicates.",
                    },
                ):
                    connection.execute(
                        """INSERT INTO versions(
                            id,dataset_id,number,label,kind,parent_id,relative_path,sha256,
                            row_count,column_count,schema_json,created_at,description
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            version["id"], dataset_id, version["number"], version["label"],
                            version["kind"], version["parent_id"],
                            version["path"].relative_to(project_root).as_posix(),
                            version["sha256"], len(version["frame"]), len(version["frame"].columns),
                            version["schema_json"], stamp, version["description"],
                        ),
                    )
                connection.execute(
                    """INSERT INTO preparation_runs(
                        id,project_id,dataset_id,input_version_id,output_version_id,
                        operations_json,fitted_json,metrics_json,status,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        preparation_run_id, project_id, dataset_id, original_version_id,
                        processed_version_id, operations_json, fitted_json, metrics_json,
                        "completed", stamp,
                    ),
                )
            dataset_records[dataset_definition["dataset_file"]] = {
                "id": dataset_id,
                "version_id": processed_version_id,
                "frame": prepared,
                "checksum": processed_hash,
            }

        primary = dataset_records[definition["dataset_file"]]
        prepared = primary["frame"]
        analytics_columns = [
            column for column in definition["analytics_columns"]
            if column in prepared.columns and pd.api.types.is_numeric_dtype(prepared[column])
        ]
        if not analytics_columns:
            raise ValueError(f"Demo project '{definition['key']}' has no configured numeric analytics features.")

        analytics_records = []
        for method in ("correlation", "pca", "kmeans", "outliers"):
            result = run_advanced_analysis(
                prepared, method, analytics_columns, {"components": 2, "clusters": 3},
            )
            result.update({
                "id": str(uuid.uuid4()),
                "project_id": project_id,
                "dataset_id": primary["id"],
                "version_id": primary["version_id"],
                "checksum": primary["checksum"],
                "created_at": stamp,
            })
            analytics_records.append((method, result))

        charts = []
        for chart_definition in definition["charts"]:
            dataset = dataset_records[chart_definition["dataset_file"]]
            charts.append({
                "dataset_id": dataset["id"],
                "version_id": dataset["version_id"],
                "chart_config": chart_definition["chart_config"],
                "filters": [],
                "kpis": chart_definition.get("kpis", []),
            })

        with database() as connection:
            dashboard_id = str(uuid.uuid4())
            connection.execute(
                """INSERT INTO dashboards(id,project_id,name,config_json,created_at,updated_at)
                VALUES(?,?,?,?,?,?)""",
                (
                    dashboard_id, project_id, definition["report_name"],
                    json.dumps({"charts": charts}, ensure_ascii=False), stamp, stamp,
                ),
            )
            for method, result in analytics_records:
                connection.execute(
                    """INSERT INTO analysis_runs(
                        id,project_id,dataset_id,version_id,kind,result_json,created_at
                    ) VALUES(?,?,?,?,?,?,?)""",
                    (
                        result["id"], project_id, result["dataset_id"], result["version_id"],
                        method, json.dumps(result, ensure_ascii=False), stamp,
                    ),
                )
        experiment_count = _save_demo_experiments(
            definition,
            owner_id=owner_id,
            project_id=project_id,
            project_root=project_root,
            database=database,
            dataset=primary,
        )
        if experiment_count != len(definition.get("experiments", [])):
            raise RuntimeError("Not all configured showcase experiments were saved.")
        with database() as connection:
            connection.execute(
                "INSERT INTO demo_project_instances(owner_id,demo_key,project_id) VALUES(?,?,?)",
                (owner_id, definition["key"], project_id),
            )
            connection.execute("UPDATE projects SET updated_at=? WHERE id=?", (stamp, project_id))
    except Exception:
        if project_root is None:
            with database() as connection:
                row = connection.execute("SELECT folder_name FROM projects WHERE id=?", (project_id,)).fetchone()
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
                (SELECT COUNT(*) FROM datasets all_d WHERE all_d.project_id=p.id AND all_d.status='ready') AS dataset_count,
                (SELECT group_concat(all_d.name, ', ') FROM datasets all_d WHERE all_d.project_id=p.id AND all_d.status='ready') AS dataset_names,
                (SELECT COUNT(*) FROM versions v WHERE v.dataset_id=d.id) AS version_count,
                (SELECT COUNT(*) FROM dashboards b WHERE b.project_id=p.id) AS dashboard_count,
                (SELECT COUNT(*) FROM analysis_runs a WHERE a.project_id=p.id) AS analysis_count,
                (SELECT COUNT(*) FROM ml_runs m WHERE m.project_id=p.id) AS model_count
            FROM demo_project_instances i
            JOIN projects p ON p.id=i.project_id
            JOIN datasets d ON d.project_id=p.id AND d.status='ready'
                AND d.original_filename=CASE i.demo_key
                    WHEN 'retail-sales' THEN 'olist_order_items_dataset.csv'
                    WHEN 'student-performance' THEN 'bank-additional-full.csv'
                    ELSE 'ai4i2020.csv' END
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
            "dataset_count": 1 + len(definition.get("datasets", [])),
            "dataset_names": [
                definition["dataset_name"],
                *(item["dataset_name"] for item in definition.get("datasets", [])),
            ],
            "row_count": int(len(original)),
            "column_count": int(len(original.columns)),
            "version_count": 2,
            "dashboard_count": 1,
            "analysis_count": 4,
            "model_count": len(definition.get("experiments", [])),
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
        "datasets": [
            {"name": definition["dataset_name"], "file": definition["dataset_file"]},
            *[
                {"name": item["dataset_name"], "file": item["dataset_file"]}
                for item in definition.get("datasets", [])
            ],
        ],
        "original": serialize_frame(original),
        "prepared": serialize_frame(prepared),
    }


def _owned_demo_summary(database: Callable, owner_id: str, demo_key: str) -> dict[str, Any] | None:
    with database() as connection:
        row = connection.execute(
            """SELECT p.id AS project_id,p.name AS project_name,p.description,
                d.id AS dataset_id,d.name AS dataset_name,d.row_count,d.column_count,
                (SELECT COUNT(*) FROM datasets all_d WHERE all_d.project_id=p.id AND all_d.status='ready') AS dataset_count,
                (SELECT group_concat(all_d.name, ', ') FROM datasets all_d WHERE all_d.project_id=p.id AND all_d.status='ready') AS dataset_names,
                (SELECT COUNT(*) FROM versions v WHERE v.dataset_id=d.id) AS version_count,
                (SELECT COUNT(*) FROM dashboards b WHERE b.project_id=p.id) AS dashboard_count,
                (SELECT COUNT(*) FROM analysis_runs a WHERE a.project_id=p.id) AS analysis_count,
                (SELECT COUNT(*) FROM ml_runs m WHERE m.project_id=p.id) AS model_count
            FROM demo_project_instances i
            JOIN projects p ON p.id=i.project_id
            JOIN datasets d ON d.project_id=p.id AND d.status='ready'
                AND d.original_filename=CASE i.demo_key
                    WHEN 'retail-sales' THEN 'olist_order_items_dataset.csv'
                    WHEN 'student-performance' THEN 'bank-additional-full.csv'
                    ELSE 'ai4i2020.csv' END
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
