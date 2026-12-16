"""Build compact assistant context from ownership-checked PyBI records."""

import json
from typing import Any


def build_authorized_context(
    *,
    user_id: str,
    project_id: str | None,
    dataset_id: str | None,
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
    }
    if dataset is None:
        return result

    # read_version verifies ownership, the immutable artifact path, and SHA-256.
    version, _, frame = pybi.read_version(dataset_id)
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
        "rows": int(len(frame)),
        "columns": int(len(frame.columns)),
        "quality": quality,
        "profile": profile,
        "recent_preparation_runs": recent_runs,
    }
    return result
