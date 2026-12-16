"""Build compact assistant context from ownership-checked PyBI records."""

import json
from typing import Any


def build_authorized_context(
    *,
    user_id: str,
    project_id: str | None,
    dataset_id: str | None,
    version_id: str | None = None,
) -> dict[str, Any]:
    from app import main as pybi
    from app.auth_scope import require_dataset_owner, require_project_owner
    from app.services.analysis import exploratory_summary
    from app.services.preparation import quality_report

    project = None
    dataset = None
    if dataset_id:
        dataset = require_dataset_owner(dataset_id, user_id)
        if project_id and dataset["project_id"] != project_id:
            raise PermissionError("The selected dataset is not part of this project.")
        project_id = dataset["project_id"]

    if project_id:
        project_row = require_project_owner(project_id, user_id)
        project = {
            "name": project_row["name"],
            "description": project_row["description"],
        }

    result: dict[str, Any] = {
        "active_project": project,
        "active_dataset": None,
        "recent_analysis_runs": [],
        "recent_model_experiments": [],
    }
    if project_id:
        with pybi.db() as connection:
            analytics = connection.execute(
                "SELECT kind,result_json,created_at FROM analysis_runs WHERE project_id=? ORDER BY created_at DESC LIMIT 5",
                (project_id,),
            ).fetchall()
            experiments = connection.execute(
                "SELECT name,task,algorithm,target,version_id,metrics_json,created_at FROM ml_runs WHERE project_id=? ORDER BY created_at DESC LIMIT 5",
                (project_id,),
            ).fetchall()
        result["recent_analysis_runs"] = [{"method": row["kind"], "created_at": row["created_at"], "result": _compact_analysis(json.loads(row["result_json"]))} for row in analytics]
        result["recent_model_experiments"] = [{"name": row["name"], "task": row["task"], "algorithm": row["algorithm"], "target": row["target"], "version_id": row["version_id"], "metrics": _compact_analysis(json.loads(row["metrics_json"])), "created_at": row["created_at"]} for row in experiments]
    if dataset is None:
        return result

    # read_version verifies ownership, the immutable artifact path, and SHA-256.
    version, _, frame = pybi.read_version(dataset_id, version_id)
    quality = quality_report(frame)
    quality["fields"] = quality["fields"][:40]
    profile = exploratory_summary(frame)
    profile.pop("category_options", None)
    profile["fields"] = profile["fields"][:40]
    profile["distributions"] = {
        name: {
            "kind": values.get("kind"),
            "labels": values.get("labels", [])[:8],
            "values": values.get("values", [])[:8],
        }
        for name, values in list(profile.get("distributions", {}).items())[:20]
    }
    profile["numeric_columns"] = profile["numeric_columns"][:20]
    profile["categorical_columns"] = profile["categorical_columns"][:20]
    profile["datetime_columns"] = profile["datetime_columns"][:20]

    with pybi.db() as connection:
        runs = connection.execute(
            """SELECT operations_json, metrics_json, status, created_at
            FROM preparation_runs WHERE dataset_id=?
            ORDER BY created_at DESC LIMIT 5""",
            (dataset_id,),
        ).fetchall()
    recent_runs = []
    for run in runs:
        operations = json.loads(run["operations_json"])
        metrics = json.loads(run["metrics_json"])
        metric_summary = {}
        for phase in ("before", "after"):
            quality_metrics = metrics.get(phase, {})
            if isinstance(quality_metrics, dict):
                metric_summary[phase] = {
                    key: quality_metrics.get(key)
                    for key in ("rows", "columns", "missing_cells", "missing_percent", "duplicate_rows")
                    if key in quality_metrics
                }
        recent_runs.append({
            "status": run["status"],
            "created_at": run["created_at"],
            "operations": [item.get("operation") for item in operations if isinstance(item, dict)],
            "metrics": metric_summary,
        })

    result["active_dataset"] = {
        "name": dataset["name"],
        "format": dataset["format"],
        "version": version["label"],
        "version_id": version["id"],
        "checksum": version["sha256"],
        "rows": int(len(frame)),
        "columns": int(len(frame.columns)),
        "quality": quality,
        "profile": profile,
        "recent_preparation_runs": recent_runs,
    }
    return result


def _compact_analysis(value: dict[str, Any]) -> dict[str, Any]:
    """Keep only small, interpretable metrics; never forward row-level outputs."""
    allowed = ("method", "rows_used", "features", "explained_variance", "clusters", "inertia", "outliers", "inliers", "noise_points", "p_value", "significant_at_05", "correlation_method", "parameters", "accuracy", "roc_auc", "f1_weighted", "precision_weighted", "recall_weighted", "mae", "rmse", "r2", "target", "version_id")
    summary = {key: value[key] for key in allowed if key in value}
    for key in ("features", "explained_variance"):
        if isinstance(summary.get(key), list):
            summary[key] = summary[key][:20]
    return summary
