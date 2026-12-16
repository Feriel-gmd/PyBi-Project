"""Model training, registry, and prediction API routes."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.auth_scope import require_project_owner
from app.services.model_training import train_model

router = APIRouter(tags=["machine learning"])
_database: Callable | None = None
_get_dataset: Callable | None = None
_read_version: Callable | None = None
_project_path: Callable | None = None


def configure(
    database: Callable,
    get_dataset: Callable,
    read_version: Callable,
    project_path: Callable,
) -> None:
    global _database, _get_dataset, _read_version, _project_path
    _database = database
    _get_dataset = get_dataset
    _read_version = read_version
    _project_path = project_path
    with database() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS ml_runs (
              id TEXT PRIMARY KEY,
              project_id TEXT NOT NULL,
              dataset_id TEXT NOT NULL,
              version_id TEXT NOT NULL,
              name TEXT NOT NULL,
              task TEXT NOT NULL,
              algorithm TEXT NOT NULL,
              target TEXT NOT NULL,
              features_json TEXT NOT NULL,
              metrics_json TEXT NOT NULL,
              artifact_path TEXT NOT NULL,
              artifact_sha256 TEXT NOT NULL,
              artifact_status TEXT NOT NULL DEFAULT 'trusted',
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ml_predictions (
              id TEXT PRIMARY KEY,
              run_id TEXT NOT NULL REFERENCES ml_runs(id) ON DELETE CASCADE,
              predictions_json TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            """
        )


def _services() -> tuple[Callable, Callable, Callable, Callable]:
    if any(
        service is None
        for service in (_database, _get_dataset, _read_version, _project_path)
    ):
        raise HTTPException(503, "Machine learning services are not ready.")
    return _database, _get_dataset, _read_version, _project_path


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _checksum(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class ModelRunRequest(BaseModel):
    project_id: str
    dataset_id: str
    version_id: str | None = None
    name: str = Field(default="Experiment", min_length=1, max_length=80)
    task: str
    target: str
    features: list[str] = Field(min_length=1, max_length=40)
    algorithm: str = "random_forest"
    test_size: float = Field(default=0.2, ge=0.1, le=0.4)
    cross_validation_folds: int = Field(default=0, ge=0, le=10)
    numeric_imputation: str = "median"
    categorical_imputation: str = "most_frequent"
    scaling: str = "standard"


class PredictionRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(min_length=1, max_length=500)


def _check_project(project_id: str, dataset_id: str, get_dataset: Callable) -> None:
    dataset, _ = get_dataset(dataset_id)
    if dataset["project_id"] != project_id:
        raise HTTPException(409, "The selected dataset does not belong to this project.")


@router.post("/api/ml/runs", status_code=201)
def create_model_run(payload: ModelRunRequest):
    database, get_dataset, read_version, project_path = _services()
    _check_project(payload.project_id, payload.dataset_id, get_dataset)
    version, _, frame = read_version(payload.dataset_id, payload.version_id)

    try:
        model, metrics = train_model(
            frame,
            task=payload.task,
            target=payload.target,
            features=payload.features,
            algorithm=payload.algorithm,
            test_size=payload.test_size,
            cross_validation_folds=payload.cross_validation_folds,
            numeric_imputation=payload.numeric_imputation,
            categorical_imputation=payload.categorical_imputation,
            scaling=payload.scaling,
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        raise HTTPException(422, "The experiment could not run with these features and settings.") from error

    run_id = str(uuid.uuid4())
    stamp = _timestamp()
    directory = project_path(payload.project_id) / "models" / run_id
    directory.mkdir(parents=True, exist_ok=False)
    artifact = directory / "model.joblib"

    try:
        import joblib

        joblib.dump(model, artifact)
        relative_path = artifact.relative_to(project_path(payload.project_id)).as_posix()
        artifact_hash = _checksum(artifact)
    except Exception as error:
        artifact.unlink(missing_ok=True)
        directory.rmdir()
        raise HTTPException(500, "The trained model artifact could not be saved.") from error

    result = {
        **metrics,
        "id": run_id,
        "name": payload.name.strip(),
        "project_id": payload.project_id,
        "dataset_id": payload.dataset_id,
        "version_id": version["id"],
        "version_label": version["label"],
        "dataset_checksum": version["sha256"],
        "task": payload.task,
        "test_size": payload.test_size,
        "cross_validation_folds": payload.cross_validation_folds,
        "preprocessing_config": {"numeric_imputation": payload.numeric_imputation, "categorical_imputation": payload.categorical_imputation, "scaling": payload.scaling, "categorical_encoding": "one_hot"},
        "algorithm": payload.algorithm,
        "target": payload.target,
        "features": payload.features,
        "model_checksum": artifact_hash,
        "created_at": stamp,
    }

    try:
        with database() as connection:
            connection.execute(
                """INSERT INTO ml_runs(id,project_id,dataset_id,version_id,name,task,algorithm,target,
                features_json,metrics_json,artifact_path,artifact_sha256,artifact_status,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    run_id,
                    payload.project_id,
                    payload.dataset_id,
                    version["id"],
                    payload.name.strip(),
                    payload.task,
                    payload.algorithm,
                    payload.target,
                    json.dumps(payload.features),
                    json.dumps(result, ensure_ascii=False),
                    relative_path,
                    artifact_hash,
                    "trusted",
                    stamp,
                ),
            )
    except Exception as error:
        artifact.unlink(missing_ok=True)
        directory.rmdir()
        raise HTTPException(500, "The experiment could not be registered.") from error

    return result


@router.get("/api/projects/{project_id}/ml/runs")
def list_model_runs(project_id: str):
    database, _, _, _ = _services()
    require_project_owner(project_id)
    with database() as connection:
        rows = connection.execute(
            "SELECT * FROM ml_runs WHERE project_id=? ORDER BY created_at DESC LIMIT 100",
            (project_id,),
        ).fetchall()
    return [
        {
            **dict(row),
            "features": json.loads(row["features_json"]),
            "metrics": json.loads(row["metrics_json"]),
        }
        for row in rows
    ]


@router.post("/api/ml/runs/{run_id}/predict")
def predict_with_model(run_id: str, payload: PredictionRequest):
    database, _, _, project_path = _services()
    with database() as connection:
        run = connection.execute("SELECT * FROM ml_runs WHERE id=?", (run_id,)).fetchone()
    if run is None:
        raise HTTPException(404, "Experiment not found.")
    project_root = project_path(run["project_id"]).resolve()
    if run["artifact_status"] != "trusted":
        raise HTTPException(423, "This model artifact is quarantined and cannot run.")

    artifact = (project_root / run["artifact_path"]).resolve()
    if project_root not in artifact.parents or not artifact.is_file() or artifact.is_symlink():
        raise HTTPException(410, "The model artifact is missing or unsafe.")
    if _checksum(artifact) != run["artifact_sha256"]:
        raise HTTPException(409, "The model artifact failed its integrity check.")

    try:
        import joblib
        import pandas as pd

        model = joblib.load(artifact)
        feature_names = json.loads(run["features_json"])
        frame = pd.DataFrame(payload.rows).reindex(columns=feature_names)
        if frame.isna().all(axis=None):
            raise ValueError("Prediction rows do not contain the model's feature fields.")
        values = model.predict(frame)
        predictions = [value.item() if hasattr(value, "item") else value for value in values]
    except Exception as error:
        raise HTTPException(422, "Prediction input does not match the saved model features.") from error

    prediction_id = str(uuid.uuid4())
    stamp = _timestamp()
    with database() as connection:
        connection.execute(
            "INSERT INTO ml_predictions(id,run_id,predictions_json,created_at) VALUES(?,?,?,?)",
            (prediction_id, run_id, json.dumps(predictions, ensure_ascii=False), stamp),
        )
    return {"id": prediction_id, "run_id": run_id, "predictions": predictions, "created_at": stamp}
