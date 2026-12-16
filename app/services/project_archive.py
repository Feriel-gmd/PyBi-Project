"""Safe, project-scoped archive export and import."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid
import zipfile
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Any

MAX_ARCHIVE_BYTES = 250 * 1024 * 1024
MAX_EXPANDED_BYTES = 1024 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 5000
SUPPORTED_FORMATS = {"CSV", "XLSX", "XLS"}


@contextmanager
def _connect(database_path: Path):
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe_folder(name: str, project_id: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-_").lower()[:48]
    return f"{slug or 'project'}-{project_id[:8]}"


def _safe_archive_path(name: str) -> PurePosixPath:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (
        not normalized
        or normalized.startswith("/")
        or any(part in {"", ".", ".."} for part in normalized.split("/"))
        or (path.parts and ":" in path.parts[0])
    ):
        raise ValueError("The archive contains an unsafe path.")
    return path


def build_project_archive(
    project_id: str,
    database_path: Path,
    projects_root: Path,
) -> Path:
    """Create a self-contained ZIP containing project metadata and dataset versions."""
    with _connect(database_path) as connection:
        project = connection.execute(
            "SELECT * FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if project is None:
            raise LookupError("Project not found.")

        project_root = (projects_root / project["folder_name"]).resolve()
        if project_root.parent != projects_root.resolve() or not project_root.is_dir():
            raise ValueError("Project storage is unavailable.")

        datasets = connection.execute(
            "SELECT * FROM datasets WHERE project_id = ? AND status = 'ready' ORDER BY imported_at",
            (project_id,),
        ).fetchall()
        dashboards = [dict(row) for row in connection.execute(
            "SELECT * FROM dashboards WHERE project_id=? ORDER BY created_at", (project_id,)
        ).fetchall()]
        analysis_runs = [dict(row) for row in connection.execute(
            "SELECT * FROM analysis_runs WHERE project_id=? ORDER BY created_at", (project_id,)
        ).fetchall()]
        model_runs = [dict(row) for row in connection.execute(
            "SELECT * FROM ml_runs WHERE project_id=? ORDER BY created_at", (project_id,)
        ).fetchall()]
        model_predictions: dict[str, list[dict[str, Any]]] = {}
        for run in model_runs:
            predictions = connection.execute(
                "SELECT * FROM ml_predictions WHERE run_id=? ORDER BY created_at", (run["id"],)
            ).fetchall()
            model_predictions[run["id"]] = [dict(row) for row in predictions]
        preparation_table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='preparation_runs'"
        ).fetchone()
        preparation_runs = []
        if preparation_table:
            preparation_runs = [dict(row) for row in connection.execute(
                "SELECT * FROM preparation_runs WHERE project_id=? ORDER BY created_at",
                (project_id,),
            ).fetchall()]

        manifest: dict[str, Any] = {
            "format": "pybi-project-archive",
            "version": 3,
            "project": {
                "id": project["id"],
                "name": project["name"],
                "description": project["description"],
                "created_at": project["created_at"],
                "updated_at": project["updated_at"],
            },
            "datasets": [],
            "dashboards": dashboards,
            "analysis_runs": analysis_runs,
            "ml_runs": [],
            "preparation_runs": preparation_runs,
        }
        payloads: list[tuple[str, Path]] = []

        for dataset in datasets:
            version_rows = connection.execute(
                "SELECT * FROM versions WHERE dataset_id = ? ORDER BY number",
                (dataset["id"],),
            ).fetchall()
            dataset_record = {
                key: dataset[key]
                for key in (
                    "id", "name", "original_filename", "format", "imported_at",
                    "updated_at", "active_version_id", "row_count", "column_count",
                    "schema_json", "status",
                )
            }
            dataset_record["versions"] = []

            for version in version_rows:
                relative = _safe_archive_path(version["relative_path"])
                artifact = (project_root / Path(*relative.parts)).resolve()
                if project_root not in artifact.parents or artifact.is_symlink() or not artifact.is_file():
                    raise ValueError("A dataset version artifact is missing or unsafe.")
                if _sha256(artifact) != version["sha256"]:
                    raise ValueError("A dataset version failed its integrity check.")

                member = f"payload/{dataset['id']}/{int(version['number']):04d}/{artifact.name}"
                payloads.append((member, artifact))
                dataset_record["versions"].append({
                    key: version[key]
                    for key in (
                        "id", "number", "label", "kind", "parent_id", "sha256",
                        "row_count", "column_count", "schema_json", "created_at", "description",
                    )
                } | {"archive_path": member})

            manifest["datasets"].append(dataset_record)

        for run in model_runs:
            artifact_path = _safe_archive_path(run["artifact_path"])
            artifact = (project_root / Path(*artifact_path.parts)).resolve()
            if project_root not in artifact.parents or artifact.is_symlink() or not artifact.is_file():
                raise ValueError("A model artifact is missing or unsafe.")
            if _sha256(artifact) != run["artifact_sha256"]:
                raise ValueError("A model artifact failed its integrity check.")
            member = f"payload/models/{run['id']}/model.joblib"
            payloads.append((member, artifact))
            manifest["ml_runs"].append({
                key: run[key] for key in (
                    "id", "dataset_id", "version_id", "name", "task", "algorithm",
                    "target", "features_json", "metrics_json", "artifact_sha256", "created_at",
                )
            } | {"archive_path": member, "predictions": model_predictions[run["id"]]})

    handle, temporary_name = tempfile.mkstemp(prefix="pybi-project-", suffix=".zip")
    os.close(handle)
    archive_path = Path(temporary_name)
    try:
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
            )
            for member, artifact in payloads:
                archive.write(artifact, member)
        return archive_path
    except Exception:
        archive_path.unlink(missing_ok=True)
        raise


def import_project_archive(
    archive_bytes: bytes,
    database_path: Path,
    projects_root: Path,
    *,
    owner_id: str,
) -> dict[str, Any]:
    """Validate a ZIP completely, then stage and register the project atomically."""
    if not owner_id.strip():
        raise ValueError("An account owner is required to import a project archive.")
    if not archive_bytes or len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise ValueError("The project archive is empty or larger than the 250 MB limit.")

    try:
        archive = zipfile.ZipFile(BytesIO(archive_bytes))
    except (zipfile.BadZipFile, OSError) as error:
        raise ValueError("The uploaded file is not a valid project archive.") from error

    with archive:
        members = archive.infolist()
        if not members or len(members) > MAX_ARCHIVE_MEMBERS:
            raise ValueError("The archive has an invalid number of files.")
        if sum(member.file_size for member in members) > MAX_EXPANDED_BYTES:
            raise ValueError("The project archive expands beyond the 1 GB limit.")

        by_name: dict[str, zipfile.ZipInfo] = {}
        for member in members:
            path = _safe_archive_path(member.filename.rstrip("/"))
            if member.is_dir():
                continue
            if path.as_posix() in by_name:
                raise ValueError("The archive contains duplicate file paths.")
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError("The archive cannot contain symbolic links.")
            by_name[path.as_posix()] = member

        if set(by_name) - {"manifest.json"} and any(
            not name.startswith("payload/") for name in by_name if name != "manifest.json"
        ):
            raise ValueError("The archive contains an unexpected file.")
        if "manifest.json" not in by_name:
            raise ValueError("The archive is missing its manifest.")

        try:
            manifest = json.loads(archive.read(by_name["manifest.json"]))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError("The archive manifest is invalid.") from error

        archive_version = manifest.get("version")
        if manifest.get("format") != "pybi-project-archive" or archive_version not in {1, 2, 3}:
            raise ValueError("This project archive format is not supported.")
        project = manifest.get("project")
        datasets = manifest.get("datasets")
        if not isinstance(project, dict) or not isinstance(datasets, list) or len(datasets) > 500:
            raise ValueError("Project archive metadata is incomplete or too large.")

        try:
            project_id = str(uuid.UUID(project["id"]))
            project_name = str(project["name"]).strip()
        except (KeyError, ValueError, TypeError) as error:
            raise ValueError("Project identity in the archive is invalid.") from error
        if not project_name or len(project_name) > 80:
            raise ValueError("Project name in the archive is invalid.")

        dataset_ids: set[str] = set()
        version_ids: set[str] = set()
        expected_members = {"manifest.json"}
        prepared_datasets: list[dict[str, Any]] = []

        for dataset in datasets:
            if not isinstance(dataset, dict):
                raise ValueError("Dataset metadata in the archive is invalid.")
            try:
                dataset_id = str(uuid.UUID(dataset["id"]))
                active_id = str(uuid.UUID(dataset["active_version_id"]))
                dataset_name = str(dataset["name"]).strip()
                file_format = str(dataset["format"]).upper()
            except (KeyError, ValueError, TypeError) as error:
                raise ValueError("Dataset identity in the archive is invalid.") from error
            if dataset_id in dataset_ids or not dataset_name or len(dataset_name) > 80:
                raise ValueError("Dataset names and IDs must be unique and valid.")
            if file_format not in SUPPORTED_FORMATS:
                raise ValueError("The archive contains an unsupported dataset format.")
            try:
                dataset_schema = json.loads(dataset["schema_json"])
                row_count = int(dataset["row_count"])
                column_count = int(dataset["column_count"])
            except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
                raise ValueError("Dataset schema or dimensions in the archive are invalid.") from error
            if (not isinstance(dataset_schema, list) or row_count < 0 or column_count < 0
                    or not str(dataset.get("original_filename", "")).strip()):
                raise ValueError("Dataset schema or dimensions in the archive are invalid.")
            dataset_ids.add(dataset_id)

            versions = dataset.get("versions")
            if not isinstance(versions, list) or not versions or len(versions) > 1000:
                raise ValueError("A dataset in the archive has no valid version history.")
            prepared_versions = []
            version_numbers: set[int] = set()
            original_versions = 0
            for version in versions:
                try:
                    version_id = str(uuid.UUID(version["id"]))
                    number = int(version["number"])
                    expected_sha = str(version["sha256"])
                    archive_path = _safe_archive_path(version["archive_path"]).as_posix()
                    label = str(version["label"])
                    kind = str(version["kind"])
                except (KeyError, ValueError, TypeError) as error:
                    raise ValueError("Dataset version metadata in the archive is invalid.") from error
                if version_id in version_ids or number < 1 or kind not in {"original", "processed"}:
                    raise ValueError("Dataset version identities or types are invalid.")
                if number in version_numbers or (kind == "original" and number != 1):
                    raise ValueError("Dataset version numbers are duplicated or inconsistent.")
                version_numbers.add(number)
                original_versions += kind == "original"
                try:
                    version_schema = json.loads(version["schema_json"])
                    version_rows = int(version["row_count"])
                    version_columns = int(version["column_count"])
                except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
                    raise ValueError("Dataset version schema or dimensions are invalid.") from error
                if not isinstance(version_schema, list) or version_rows < 0 or version_columns < 0:
                    raise ValueError("Dataset version schema or dimensions are invalid.")
                if len(expected_sha) != 64 or any(char not in "0123456789abcdef" for char in expected_sha.lower()):
                    raise ValueError("A dataset version checksum is invalid.")
                if not archive_path.startswith(f"payload/{dataset_id}/") or archive_path not in by_name:
                    raise ValueError("A dataset version is missing its archived file.")
                version_ids.add(version_id)
                expected_members.add(archive_path)
                version_member = by_name[archive_path]
                content = archive.read(version_member)
                actual_sha = hashlib.sha256(content).hexdigest()
                if actual_sha != expected_sha:
                    raise ValueError("A dataset version checksum does not match its archived file.")
                prepared_versions.append({**version, "id": version_id, "number": number,
                                          "label": label, "kind": kind, "archive_path": archive_path,
                                          "content": content})

            if original_versions != 1:
                raise ValueError("Each dataset archive must contain exactly one original version.")
            if any(version.get("parent_id") and version["parent_id"] not in {v["id"] for v in prepared_versions}
                   for version in prepared_versions):
                raise ValueError("A dataset version references a parent outside its own history.")
            if active_id not in {version["id"] for version in prepared_versions}:
                raise ValueError("The active dataset version is missing from the archive.")
            prepared_datasets.append({**dataset, "id": dataset_id, "name": dataset_name,
                                      "format": file_format, "active_version_id": active_id,
                                      "versions": prepared_versions})

        prepared_resources = {"dashboards": [], "analysis_runs": [], "ml_runs": [], "preparation_runs": []}
        if archive_version in {2, 3}:
            dataset_map = {dataset["id"]: dataset for dataset in prepared_datasets}
            version_dataset = {
                version["id"]: dataset["id"]
                for dataset in prepared_datasets
                for version in dataset["versions"]
            }
            dashboards = manifest.get("dashboards", [])
            analysis_runs = manifest.get("analysis_runs", [])
            ml_runs = manifest.get("ml_runs", [])
            preparation_runs = manifest.get("preparation_runs", [])
            if any(not isinstance(value, list) for value in (dashboards, analysis_runs, ml_runs, preparation_runs)):
                raise ValueError("Analytical resource metadata in the archive is invalid.")
            if (len(dashboards) > 5000 or len(analysis_runs) > 10000 or len(ml_runs) > 1000
                    or len(preparation_runs) > 10000):
                raise ValueError("The archive contains too many analytical resources.")

            for dashboard in dashboards:
                try:
                    config_text = dashboard["config_json"]
                    if not isinstance(config_text, str) or len(config_text.encode("utf-8")) > 100_000:
                        raise ValueError("Dashboard configuration is invalid or too large.")
                    dashboard_id = str(uuid.UUID(dashboard["id"]))
                    name = str(dashboard["name"]).strip()
                    created_at = str(dashboard["created_at"])
                    updated_at = str(dashboard["updated_at"])
                    config = json.loads(config_text)
                except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
                    raise ValueError("Dashboard metadata in the archive is invalid.") from error
                if not name or len(name) > 80 or not isinstance(config, dict):
                    raise ValueError("Dashboard metadata in the archive is invalid.")
                dataset_id = config.get("dataset_id")
                version_id = config.get("version_id")
                if dataset_id and (
                    dataset_id not in dataset_map
                    or (version_id and version_dataset.get(version_id) != dataset_id)
                ):
                    raise ValueError("A dashboard references a dataset or version outside this project.")
                prepared_resources["dashboards"].append({
                    "id": dashboard_id, "name": name,
                    "config_json": json.dumps(config, ensure_ascii=False),
                    "created_at": created_at, "updated_at": updated_at,
                })

            for record in analysis_runs:
                try:
                    result_text = record["result_json"]
                    if not isinstance(result_text, str) or len(result_text.encode("utf-8")) > 1_000_000:
                        raise ValueError("Analysis result is invalid or too large.")
                    run_id = str(uuid.UUID(record["id"]))
                    dataset_id = str(uuid.UUID(record["dataset_id"]))
                    version_id = str(uuid.UUID(record["version_id"]))
                    kind = str(record["kind"])
                    created_at = str(record["created_at"])
                    result = json.loads(result_text)
                except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
                    raise ValueError("Analysis run metadata in the archive is invalid.") from error
                if dataset_id not in dataset_map or version_dataset.get(version_id) != dataset_id or not isinstance(result, dict):
                    raise ValueError("An analysis run references a dataset or version outside this project.")
                prepared_resources["analysis_runs"].append({
                    "id": run_id, "dataset_id": dataset_id, "version_id": version_id,
                    "kind": kind, "result_json": json.dumps(result, ensure_ascii=False),
                    "created_at": created_at,
                })

            for record in preparation_runs:
                try:
                    run_id = str(uuid.UUID(record["id"]))
                    dataset_id = str(uuid.UUID(record["dataset_id"]))
                    input_version_id = str(uuid.UUID(record["input_version_id"]))
                    output_version_id = str(uuid.UUID(record["output_version_id"]))
                    operations = json.loads(record["operations_json"])
                    fitted = json.loads(record["fitted_json"])
                    metrics = json.loads(record["metrics_json"])
                    created_at = str(record["created_at"])
                except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
                    raise ValueError("Preparation history in the archive is invalid.") from error
                if (dataset_id not in dataset_map
                        or version_dataset.get(input_version_id) != dataset_id
                        or version_dataset.get(output_version_id) != dataset_id
                        or not isinstance(operations, list) or not 1 <= len(operations) <= 20
                        or not isinstance(fitted, list) or len(fitted) != len(operations)
                        or not isinstance(metrics, dict)):
                    raise ValueError("Preparation history references invalid versions or parameters.")
                prepared_resources["preparation_runs"].append({
                    "id": run_id,
                    "dataset_id": dataset_id,
                    "input_version_id": input_version_id,
                    "output_version_id": output_version_id,
                    "operations_json": json.dumps(operations, ensure_ascii=False),
                    "fitted_json": json.dumps(fitted, ensure_ascii=False),
                    "metrics_json": json.dumps(metrics, ensure_ascii=False),
                    "status": str(record.get("status", "completed")),
                    "created_at": created_at,
                })

            seen_runs: set[str] = set()
            for record in ml_runs:
                try:
                    run_id = str(uuid.UUID(record["id"]))
                    dataset_id = str(uuid.UUID(record["dataset_id"]))
                    version_id = str(uuid.UUID(record["version_id"]))
                    artifact_member = _safe_archive_path(record["archive_path"]).as_posix()
                    artifact_hash = str(record["artifact_sha256"])
                    predictions = record.get("predictions", [])
                except (KeyError, ValueError, TypeError) as error:
                    raise ValueError("Model metadata in the archive is invalid.") from error
                if (run_id in seen_runs or dataset_id not in dataset_map or version_dataset.get(version_id) != dataset_id
                        or not artifact_member.startswith(f"payload/models/{run_id}/")
                        or artifact_member not in by_name or len(artifact_hash) != 64
                        or any(char not in "0123456789abcdef" for char in artifact_hash.lower())
                        or not isinstance(predictions, list) or len(predictions) > 10000):
                    raise ValueError("A model run in the archive is invalid or references missing data.")
                model_bytes = archive.read(by_name[artifact_member])
                if hashlib.sha256(model_bytes).hexdigest() != artifact_hash:
                    raise ValueError("A model artifact checksum does not match its archived file.")
                expected_members.add(artifact_member)
                seen_runs.add(run_id)
                try:
                    features = json.loads(record["features_json"])
                    metrics = json.loads(record["metrics_json"])
                except (KeyError, TypeError, json.JSONDecodeError) as error:
                    raise ValueError("Model metrics in the archive are invalid.") from error
                if (not isinstance(features, list) or not isinstance(metrics, dict)
                        or len(record["features_json"].encode("utf-8")) > 100_000
                        or len(record["metrics_json"].encode("utf-8")) > 1_000_000):
                    raise ValueError("Model metadata in the archive is too large or invalid.")
                prepared_resources["ml_runs"].append({
                    "id": run_id, "dataset_id": dataset_id, "version_id": version_id,
                    "name": str(record["name"])[:80], "task": str(record["task"]),
                    "algorithm": str(record["algorithm"]), "target": str(record["target"]),
                    "features_json": json.dumps(features, ensure_ascii=False),
                    "metrics_json": json.dumps(metrics, ensure_ascii=False),
                    "artifact_sha256": artifact_hash, "created_at": str(record["created_at"]),
                    "archive_path": artifact_member, "artifact_content": model_bytes,
                    "predictions": predictions,
                })
                for prediction in predictions:
                    try:
                        prediction_id = str(uuid.UUID(prediction["id"]))
                        values = json.loads(prediction["predictions_json"])
                        created_at = str(prediction["created_at"])
                    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
                        raise ValueError("Prediction history in the archive is invalid.") from error
                    if not isinstance(values, list) or len(values) > 10000:
                        raise ValueError("Prediction history in the archive is too large.")
                    if any(
                        prior["id"] == prediction_id
                        for prior in prepared_resources["ml_runs"][-1]["predictions"]
                        if prior is not prediction
                    ):
                        raise ValueError("Prediction IDs must be unique within a model run.")
                    prediction["id"] = prediction_id
                    prediction["predictions_json"] = json.dumps(values, ensure_ascii=False)
                    prediction["created_at"] = created_at

        if set(by_name) != expected_members:
            raise ValueError("The archive contains unreferenced or unexpected files.")

    projects_root.mkdir(parents=True, exist_ok=True)
    folder_name = _safe_folder(project_name, project_id)
    final_path = (projects_root / folder_name).resolve()
    if final_path.parent != projects_root.resolve() or final_path.exists():
        raise FileExistsError("A project with this name already exists in local storage.")
    with _connect(database_path) as connection:
        if connection.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise FileExistsError("This project archive has already been imported.")

    staging_path = projects_root / f".import-{uuid.uuid4().hex}"
    staging_path.mkdir(parents=True, exist_ok=False)
    (staging_path / "datasets").mkdir()
    stamp = project.get("updated_at") or project.get("created_at")
    staged_records: list[tuple[dict[str, Any], dict[str, Any], str]] = []
    staged_models: list[tuple[dict[str, Any], str]] = []
    try:
        for dataset in prepared_datasets:
            for version in dataset["versions"]:
                extension = Path(version["archive_path"]).suffix.lower()
                if extension not in {".csv", ".xlsx", ".xls"}:
                    raise ValueError("A dataset artifact has an unsupported file extension.")
                version_dir = staging_path / "datasets" / dataset["id"] / "versions" / f"v{version['number']:04d}"
                version_dir.mkdir(parents=True, exist_ok=True)
                artifact_name = "source" + extension if version["kind"] == "original" else "data" + extension
                artifact = version_dir / artifact_name
                with artifact.open("xb") as output:
                    output.write(version["content"])
                    output.flush()
                    os.fsync(output.fileno())
                relative_path = artifact.relative_to(staging_path).as_posix()
                staged_records.append((dataset, version, relative_path))

        for model in prepared_resources["ml_runs"]:
            model_dir = staging_path / "models" / "quarantine" / model["id"]
            model_dir.mkdir(parents=True, exist_ok=False)
            artifact = model_dir / "model.joblib.quarantined"
            with artifact.open("xb") as output:
                output.write(model["artifact_content"])
                output.flush()
                os.fsync(output.fileno())
            staged_models.append((model, artifact.relative_to(staging_path).as_posix()))

        staging_path.rename(final_path)
        with _connect(database_path) as connection:
            connection.execute(
                """INSERT INTO projects(
                    id,name,description,folder_name,created_at,updated_at,owner_id
                ) VALUES(?,?,?,?,?,?,?)""",
                (project_id, project_name, str(project.get("description", ""))[:500], folder_name,
                 str(project.get("created_at") or stamp), str(stamp or project.get("created_at")),
                 owner_id),
            )
            for dataset in prepared_datasets:
                connection.execute(
                    """INSERT INTO datasets(id,project_id,name,original_filename,format,imported_at,updated_at,
                    active_version_id,row_count,column_count,schema_json,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (dataset["id"], project_id, dataset["name"], Path(dataset["original_filename"]).name,
                     dataset["format"], dataset["imported_at"], dataset["updated_at"], dataset["active_version_id"],
                     dataset["row_count"], dataset["column_count"], dataset["schema_json"], "ready"),
                )
                for _, version, relative_path in (item for item in staged_records if item[0]["id"] == dataset["id"]):
                    connection.execute(
                        """INSERT INTO versions(id,dataset_id,number,label,kind,parent_id,relative_path,sha256,
                        row_count,column_count,schema_json,created_at,description) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (version["id"], dataset["id"], version["number"], version["label"], version["kind"],
                         version.get("parent_id"), relative_path, version["sha256"], version["row_count"],
                         version["column_count"], version["schema_json"], version["created_at"],
                         version.get("description", "")),
                    )
            for dashboard in prepared_resources["dashboards"]:
                connection.execute(
                    "INSERT INTO dashboards(id,project_id,name,config_json,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                    (dashboard["id"], project_id, dashboard["name"], dashboard["config_json"], dashboard["created_at"], dashboard["updated_at"]),
                )
            for run in prepared_resources["analysis_runs"]:
                connection.execute(
                    "INSERT INTO analysis_runs(id,project_id,dataset_id,version_id,kind,result_json,created_at) VALUES(?,?,?,?,?,?,?)",
                    (run["id"], project_id, run["dataset_id"], run["version_id"], run["kind"], run["result_json"], run["created_at"]),
                )
            for run in prepared_resources["preparation_runs"]:
                connection.execute(
                    """INSERT INTO preparation_runs(
                    id,project_id,dataset_id,input_version_id,output_version_id,
                    operations_json,fitted_json,metrics_json,status,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (run["id"], project_id, run["dataset_id"], run["input_version_id"],
                     run["output_version_id"], run["operations_json"], run["fitted_json"],
                     run["metrics_json"], run["status"], run["created_at"]),
                )
            for model, relative_path in staged_models:
                connection.execute(
                    """INSERT INTO ml_runs(id,project_id,dataset_id,version_id,name,task,algorithm,target,
                    features_json,metrics_json,artifact_path,artifact_sha256,artifact_status,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (model["id"], project_id, model["dataset_id"], model["version_id"], model["name"],
                     model["task"], model["algorithm"], model["target"], model["features_json"],
                     model["metrics_json"], relative_path, model["artifact_sha256"], "quarantined", model["created_at"]),
                )
                for prediction in model["predictions"]:
                    connection.execute(
                        "INSERT INTO ml_predictions(id,run_id,predictions_json,created_at) VALUES(?,?,?,?)",
                        (prediction["id"], model["id"], prediction["predictions_json"], prediction["created_at"]),
                    )
    except Exception:
        shutil.rmtree(staging_path, ignore_errors=True)
        shutil.rmtree(final_path, ignore_errors=True)
        raise

    return {"id": project_id, "name": project_name, "folder_name": folder_name,
            "datasets": len(prepared_datasets), "created_at": project.get("created_at"),
            "dashboards": len(prepared_resources["dashboards"]),
            "analysis_runs": len(prepared_resources["analysis_runs"]),
            "preparation_runs": len(prepared_resources["preparation_runs"]),
            "ml_runs": len(prepared_resources["ml_runs"]),
            "quarantined_models": len(staged_models)}
