"""Preview and save dataset joins or row appends as derived versions."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal

import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.preparation import preview_records
from app.services.schema_utils import build_schema, infer_semantic_type

router = APIRouter(tags=["dataset merge"])
_database: Callable | None = None
_get_dataset: Callable | None = None
_read_version: Callable | None = None
_project_path: Callable | None = None

MAX_RESULT_ROWS = 1_000_000


def configure(database: Callable, get_dataset: Callable, read_version: Callable, project_path: Callable) -> None:
    global _database, _get_dataset, _read_version, _project_path
    _database, _get_dataset, _read_version, _project_path = database, get_dataset, read_version, project_path
    with database() as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS dataset_merges (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                result_dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
                result_version_id TEXT NOT NULL,
                operation TEXT NOT NULL,
                left_dataset_id TEXT NOT NULL,
                left_version_id TEXT NOT NULL,
                right_dataset_id TEXT NOT NULL,
                right_version_id TEXT NOT NULL,
                parameters_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        connection.execute("CREATE INDEX IF NOT EXISTS idx_dataset_merges_project ON dataset_merges(project_id, created_at DESC)")


def _services() -> tuple[Callable, Callable, Callable, Callable]:
    if not all((_database, _get_dataset, _read_version, _project_path)):
        raise HTTPException(503, "Dataset merge services are not ready.")
    return _database, _get_dataset, _read_version, _project_path


class MergeRequest(BaseModel):
    project_id: str
    operation: Literal["join", "append"]
    left_dataset_id: str
    left_version_id: str | None = None
    right_dataset_id: str
    right_version_id: str | None = None
    join_type: Literal["inner", "left", "right", "outer"] = "left"
    left_keys: list[str] = Field(default_factory=list, max_length=10)
    right_keys: list[str] = Field(default_factory=list, max_length=10)
    relationship: Literal["many_to_many", "one_to_one", "one_to_many", "many_to_one"] = "many_to_many"
    conflict_policy: Literal["suffix", "keep_left", "keep_right", "error"] = "suffix"
    left_suffix: str = Field(default="__left", min_length=1, max_length=24)
    right_suffix: str = Field(default="__right", min_length=1, max_length=24)


class MergeSaveRequest(MergeRequest):
    save_mode: Literal["derived_dataset", "new_version"] = "derived_dataset"
    result_name: str = Field(default="", max_length=80)
    target_dataset_id: str | None = None


def _load_inputs(payload: MergeRequest):
    database, get_dataset, read_version, project_path = _services()
    if payload.left_dataset_id == payload.right_dataset_id:
        raise ValueError("Choose two different source datasets.")
    left_dataset, _ = get_dataset(payload.left_dataset_id)
    right_dataset, _ = get_dataset(payload.right_dataset_id)
    for dataset in (left_dataset, right_dataset):
        if dataset["project_id"] != payload.project_id:
            raise ValueError("Both source datasets must belong to the selected project.")
    left_version, _, left_frame = read_version(payload.left_dataset_id, payload.left_version_id)
    right_version, _, right_frame = read_version(payload.right_dataset_id, payload.right_version_id)
    project_root = project_path(payload.project_id)
    return database, project_root, left_dataset, left_version, left_frame, right_dataset, right_version, right_frame


def _estimate_join_rows(left: pd.DataFrame, right: pd.DataFrame, left_keys: list[str], right_keys: list[str], how: str) -> int:
    aliases = [f"key_{index}" for index in range(len(left_keys))]
    left_keys_frame = left[left_keys].copy()
    right_keys_frame = right[right_keys].copy()
    left_keys_frame.columns = aliases
    right_keys_frame.columns = aliases
    left_counts = left_keys_frame.groupby(aliases, dropna=False, sort=False, observed=True).size().rename("left_count").reset_index()
    right_counts = right_keys_frame.groupby(aliases, dropna=False, sort=False, observed=True).size().rename("right_count").reset_index()
    counts = left_counts.merge(right_counts, how="outer", on=aliases, sort=False)
    left_count = counts["left_count"].fillna(0)
    right_count = counts["right_count"].fillna(0)
    matched = sum(int(left_rows) * int(right_rows) for left_rows, right_rows in zip(left_count, right_count))
    unmatched_left = int(left_count[right_count.eq(0)].sum())
    unmatched_right = int(right_count[left_count.eq(0)].sum())
    if how == "inner":
        return matched
    if how == "left":
        return matched + unmatched_left
    if how == "right":
        return matched + unmatched_right
    return matched + unmatched_left + unmatched_right


def _compute_merge(payload: MergeRequest, inputs=None) -> tuple[pd.DataFrame, dict[str, Any]]:
    if inputs is None:
        inputs = _load_inputs(payload)
    _, _, left_dataset, left_version, left, right_dataset, right_version, right = inputs
    warnings: list[str] = []
    conflicts = sorted((set(map(str, left.columns)) & set(map(str, right.columns))))
    shared_non_keys: list[str] = []
    validation: list[dict[str, Any]] = []

    if payload.operation == "append":
        all_columns = list(dict.fromkeys([*left.columns.tolist(), *right.columns.tolist()]))
        left_only = [str(column) for column in left.columns if column not in right.columns]
        right_only = [str(column) for column in right.columns if column not in left.columns]
        for column in set(left.columns) & set(right.columns):
            left_type = infer_semantic_type(left[column])
            right_type = infer_semantic_type(right[column])
            if left_type != right_type:
                warnings.append(f"Column '{column}' has different inferred types ({left_type} vs {right_type}); appending may coerce values.")
        if left_only or right_only:
            warnings.append(f"Schema alignment adds {len(left_only)} left-only and {len(right_only)} right-only column(s), filled with missing values where absent.")
        result = pd.concat([left.reindex(columns=all_columns), right.reindex(columns=all_columns)], ignore_index=True, sort=False)
        validation.append({"check": "schema alignment", "status": "passed", "detail": f"Aligned {len(all_columns)} columns across both sources."})
    else:
        if not payload.left_keys or len(payload.left_keys) != len(payload.right_keys):
            raise ValueError("Select the same number of join keys on both datasets.")
        if len(set(payload.left_keys)) != len(payload.left_keys) or len(set(payload.right_keys)) != len(payload.right_keys):
            raise ValueError("Each join key can be selected only once.")
        missing_left = set(payload.left_keys) - set(left.columns)
        missing_right = set(payload.right_keys) - set(right.columns)
        if missing_left or missing_right:
            raise ValueError("One or more selected join keys do not exist in the chosen dataset versions.")

        incompatible = []
        for left_key, right_key in zip(payload.left_keys, payload.right_keys):
            left_type, right_type = infer_semantic_type(left[left_key]), infer_semantic_type(right[right_key])
            validation.append({"check": f"{left_key} ↔ {right_key}", "status": "passed" if left_type == right_type else "failed", "detail": f"{left_type} ↔ {right_type}"})
            if left_type != right_type:
                incompatible.append(f"{left_key} ({left_type}) ↔ {right_key} ({right_type})")
        if incompatible:
            raise ValueError("Join key types are incompatible: " + ", ".join(incompatible))

        duplicate_left = int(left.duplicated(subset=payload.left_keys, keep=False).sum())
        duplicate_right = int(right.duplicated(subset=payload.right_keys, keep=False).sum())
        null_left = int(left[payload.left_keys].isna().any(axis=1).sum())
        null_right = int(right[payload.right_keys].isna().any(axis=1).sum())
        validation.extend([
            {"check": "duplicate keys", "status": "warning" if duplicate_left or duplicate_right else "passed", "detail": f"{duplicate_left:,} left and {duplicate_right:,} right row(s) have duplicate key values."},
            {"check": "missing keys", "status": "warning" if null_left or null_right else "passed", "detail": f"{null_left:,} left and {null_right:,} right row(s) have missing join keys."},
        ])
        if null_left or null_right:
            warnings.append("Pandas matches missing join keys to other missing keys. Review whether those matches are intended.")
        if duplicate_left or duplicate_right:
            warnings.append("Duplicate keys can multiply joined rows. Review the estimated result size and validation mode.")

        relationship_duplicates = {
            "one_to_one": (duplicate_left, duplicate_right),
            "one_to_many": (duplicate_left, 0),
            "many_to_one": (0, duplicate_right),
            "many_to_many": (0, 0),
        }[payload.relationship]
        if any(relationship_duplicates):
            raise ValueError(f"Selected relationship '{payload.relationship}' is violated by duplicate join keys.")
        if payload.conflict_policy == "error" and conflicts:
            raise ValueError("Both datasets contain same-named columns: " + ", ".join(conflicts[:12]))
        if payload.left_suffix == payload.right_suffix:
            raise ValueError("Choose different suffixes for conflicting columns.")

        estimated_rows = _estimate_join_rows(left, right, payload.left_keys, payload.right_keys, payload.join_type)
        if estimated_rows > MAX_RESULT_ROWS:
            raise ValueError(f"Estimated result has {estimated_rows:,} rows, over the {MAX_RESULT_ROWS:,} row safety limit.")
        try:
            result = left.merge(
                right,
                how=payload.join_type,
                left_on=payload.left_keys,
                right_on=payload.right_keys,
                suffixes=(payload.left_suffix, payload.right_suffix),
                sort=False,
                validate=payload.relationship,
            )
        except (ValueError, pd.errors.MergeError) as error:
            raise ValueError(f"Join could not be applied: {error}") from error

        shared_non_keys = [column for column in conflicts if column not in payload.left_keys and column not in payload.right_keys]
        if shared_non_keys and payload.conflict_policy in {"keep_left", "keep_right"}:
            remove_suffix = payload.right_suffix if payload.conflict_policy == "keep_left" else payload.left_suffix
            result = result.drop(columns=[f"{column}{remove_suffix}" for column in shared_non_keys if f"{column}{remove_suffix}" in result.columns])
        elif shared_non_keys:
            warnings.append(f"Preserved {len(shared_non_keys)} conflicting column(s) using '{payload.left_suffix}' and '{payload.right_suffix}' suffixes.")
        validation.append({"check": "row estimate", "status": "passed", "detail": f"Estimated {estimated_rows:,} output rows; actual preview has {len(result):,}."})
        if len(result) != estimated_rows:
            warnings.append("The exact row count differed from the estimate; use the preview count as the authoritative value.")

    if len(result) > MAX_RESULT_ROWS:
        raise ValueError(f"Result has {len(result):,} rows, over the {MAX_RESULT_ROWS:,} row safety limit.")
    if result.empty and not len(result.columns):
        raise ValueError("The merge produced no columns.")
    metadata = {
        "operation": payload.operation,
        "left_dataset": left_dataset["name"],
        "right_dataset": right_dataset["name"],
        "left_dataset_id": left_dataset["id"],
        "right_dataset_id": right_dataset["id"],
        "left_version_id": left_version["id"],
        "right_version_id": right_version["id"],
        "left_rows": int(len(left)),
        "right_rows": int(len(right)),
        "result_rows": int(len(result)),
        "row_delta_from_left": int(len(result) - len(left)),
        "result_columns": int(len(result.columns)),
        "conflicting_columns": shared_non_keys,
        "warnings": warnings,
        "validation": validation,
        "parameters": payload.model_dump(exclude={"project_id"}),
    }
    return result, metadata


@router.post("/api/merge/preview")
def preview_merge(payload: MergeRequest):
    try:
        result, metadata = _compute_merge(payload)
    except ValueError as error:
        return {"can_save": False, "error": str(error)}
    return {
        "can_save": True,
        **metadata,
        "schema": build_schema(result),
        "sample": preview_records(result, limit=20),
    }


@router.post("/api/merge/save", status_code=201)
def save_merge(payload: MergeSaveRequest):
    try:
        inputs = _load_inputs(payload)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    database, project_root, left_dataset, left_version, _, right_dataset, right_version, _ = inputs
    if payload.save_mode == "new_version" and not payload.target_dataset_id:
        raise HTTPException(422, "Choose the dataset that should receive the new version.")
    target = None
    if payload.save_mode == "new_version":
        target, _ = _services()[1](payload.target_dataset_id)
        if target["project_id"] != payload.project_id:
            raise HTTPException(409, "The output dataset must belong to this project.")
    name = " ".join(payload.result_name.strip().split())
    if payload.save_mode == "derived_dataset" and (not name or len(name) > 80 or any(ord(char) < 32 for char in name)):
        raise HTTPException(422, "Enter a result dataset name up to 80 characters.")

    try:
        result, metadata = _compute_merge(payload, inputs=inputs)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

    dataset_id = target["id"] if target else str(uuid.uuid4())
    merge_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    schema = build_schema(result)
    schema_json = json.dumps(schema, ensure_ascii=False)
    csv_content = result.to_csv(index=False).encode("utf-8-sig")
    digest = hashlib.sha256(csv_content).hexdigest()
    if target:
        parent_version_id = target["active_version_id"]
    else:
        version_number = 1
        parent_version_id = None
        label = "v1 · Derived merge"
        folder = project_root / "datasets" / dataset_id / "versions" / "v0001"
    if target:
        with database() as connection:
            version_number = int(connection.execute(
                "SELECT COALESCE(MAX(number),0)+1 FROM versions WHERE dataset_id=?", (dataset_id,)
            ).fetchone()[0])
        label = f"v{version_number} · Merged"
        folder = project_root / "datasets" / dataset_id / "versions" / f"v{version_number:04d}"
    artifact_name = "merged.csv"
    relative_path = (folder / artifact_name).relative_to(project_root).as_posix()
    folder.mkdir(parents=True, exist_ok=False)
    artifact_path = folder / artifact_name
    try:
        artifact_path.write_bytes(csv_content)
        with database() as connection:
            if target is None:
                slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-_").lower()[:48] or "merged-dataset"
                connection.execute(
                    """INSERT INTO datasets(id,project_id,name,original_filename,format,imported_at,updated_at,
                    active_version_id,row_count,column_count,schema_json,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (dataset_id, payload.project_id, name, f"{slug}.csv", "CSV", stamp, stamp, version_id,
                     len(result), len(result.columns), schema_json, "ready"),
                )
            connection.execute(
                """INSERT INTO versions(id,dataset_id,number,label,kind,parent_id,relative_path,sha256,
                row_count,column_count,schema_json,created_at,description) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (version_id, dataset_id, version_number, label, "derived", parent_version_id, relative_path,
                 digest, len(result), len(result.columns), schema_json, stamp, "Created by dataset merge."),
            )
            if target:
                connection.execute(
                    "UPDATE datasets SET active_version_id=?,row_count=?,column_count=?,schema_json=?,updated_at=? WHERE id=?",
                    (version_id, len(result), len(result.columns), schema_json, stamp, dataset_id),
                )
            connection.execute(
                """INSERT INTO dataset_merges(id,project_id,result_dataset_id,result_version_id,operation,
                left_dataset_id,left_version_id,right_dataset_id,right_version_id,parameters_json,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (merge_id, payload.project_id, dataset_id, version_id, payload.operation,
                 left_dataset["id"], left_version["id"], right_dataset["id"], right_version["id"],
                 json.dumps(metadata["parameters"], ensure_ascii=False), stamp),
            )
            connection.execute("UPDATE projects SET updated_at=? WHERE id=?", (stamp, payload.project_id))
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return {
        "merge_id": merge_id,
        "project_id": payload.project_id,
        "dataset_id": dataset_id,
        "version_id": version_id,
        "version_number": version_number,
        "dataset_name": target["name"] if target else name,
        "save_mode": payload.save_mode,
        "row_count": int(len(result)),
        "column_count": int(len(result.columns)),
        "warnings": metadata["warnings"],
    }


@router.get("/api/projects/{project_id}/merges")
def list_project_merges(project_id: str):
    database, _, _, _ = _services()
    from app.auth_scope import require_project_owner

    require_project_owner(project_id)
    with database() as connection:
        rows = connection.execute(
            """SELECT m.*, result.name AS result_name, left_source.name AS left_name,
            right_source.name AS right_name FROM dataset_merges m
            LEFT JOIN datasets result ON result.id=m.result_dataset_id
            LEFT JOIN datasets left_source ON left_source.id=m.left_dataset_id
            LEFT JOIN datasets right_source ON right_source.id=m.right_dataset_id
            WHERE m.project_id=? ORDER BY m.created_at DESC LIMIT 100""",
            (project_id,),
        ).fetchall()
    return [{**dict(row), "parameters": json.loads(row["parameters_json"])} for row in rows]
