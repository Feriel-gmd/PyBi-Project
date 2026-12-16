"""Regression coverage for portable, integrity-checked project archives."""

import hashlib
import io
import json
import sqlite3
import uuid
import zipfile
from pathlib import Path

import pytest

from app.services.project_archive import build_project_archive, import_project_archive


def create_catalog(database_path: Path) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.executescript(
            """
            CREATE TABLE projects (
                id TEXT PRIMARY KEY, name TEXT, description TEXT,
                folder_name TEXT UNIQUE, created_at TEXT, updated_at TEXT, owner_id TEXT
            );
            CREATE TABLE datasets (
                id TEXT PRIMARY KEY, project_id TEXT, name TEXT,
                original_filename TEXT, format TEXT, imported_at TEXT,
                updated_at TEXT, active_version_id TEXT, row_count INTEGER,
                column_count INTEGER, schema_json TEXT, status TEXT
            );
            CREATE TABLE versions (
                id TEXT PRIMARY KEY, dataset_id TEXT, number INTEGER, label TEXT,
                kind TEXT, parent_id TEXT, relative_path TEXT, sha256 TEXT,
                row_count INTEGER, column_count INTEGER, schema_json TEXT,
                created_at TEXT, description TEXT
            );
            CREATE TABLE dashboards (
                id TEXT PRIMARY KEY, project_id TEXT, name TEXT, config_json TEXT,
                created_at TEXT, updated_at TEXT
            );
            CREATE TABLE analysis_runs (
                id TEXT PRIMARY KEY, project_id TEXT, dataset_id TEXT,
                version_id TEXT, kind TEXT, result_json TEXT, created_at TEXT
            );
            CREATE TABLE ml_runs (
                id TEXT PRIMARY KEY, project_id TEXT, dataset_id TEXT,
                version_id TEXT, name TEXT, task TEXT, algorithm TEXT, target TEXT,
                features_json TEXT, metrics_json TEXT, artifact_path TEXT,
                artifact_sha256 TEXT, artifact_status TEXT, created_at TEXT
            );
            CREATE TABLE ml_predictions (
                id TEXT PRIMARY KEY, run_id TEXT, predictions_json TEXT,
                created_at TEXT
            );
            """
        )


def make_project(tmp_path: Path) -> tuple[Path, Path, str]:
    database_path = tmp_path / "catalog.sqlite3"
    projects_root = tmp_path / "projects"
    projects_root.mkdir()
    create_catalog(database_path)

    project_id = str(uuid.uuid4())
    dataset_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    model_id = str(uuid.uuid4())
    prediction_id = str(uuid.uuid4())
    stamp = "2026-12-14T00:00:00+00:00"
    folder_name = "sample-project"
    project_root = projects_root / folder_name
    dataset_file = project_root / "datasets" / dataset_id / "versions" / "v0001" / "source.csv"
    model_file = project_root / "models" / model_id / "model.joblib"
    dataset_file.parent.mkdir(parents=True)
    model_file.parent.mkdir(parents=True)
    dataset_file.write_bytes(b"x,y\n1,2\n")
    model_file.write_bytes(b"untrusted model bytes; never deserialize on import")
    dataset_hash = hashlib.sha256(dataset_file.read_bytes()).hexdigest()
    model_hash = hashlib.sha256(model_file.read_bytes()).hexdigest()

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO projects VALUES(?,?,?,?,?,?,?)",
            (project_id, "Sample", "Archive test", folder_name, stamp, stamp, "owner"),
        )
        connection.execute(
            "INSERT INTO datasets VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (dataset_id, project_id, "Data", "data.csv", "CSV", stamp, stamp,
             version_id, 1, 2, '[{"name":"x"},{"name":"y"}]', "ready"),
        )
        connection.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (version_id, dataset_id, 1, "v1", "original", None,
             f"datasets/{dataset_id}/versions/v0001/source.csv", dataset_hash,
             1, 2, '[{"name":"x"},{"name":"y"}]', stamp, "Original"),
        )
        dashboard_config = json.dumps({
            "dataset_id": dataset_id, "version_id": version_id,
            "column": "x", "labels": ["1"], "values": [1],
        })
        connection.execute(
            "INSERT INTO dashboards VALUES(?,?,?,?,?,?)",
            (str(uuid.uuid4()), project_id, "Overview", dashboard_config, stamp, stamp),
        )
        connection.execute(
            "INSERT INTO analysis_runs VALUES(?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), project_id, dataset_id, version_id,
             "correlation", '{"method":"correlation"}', stamp),
        )
        connection.execute(
            "INSERT INTO ml_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (model_id, project_id, dataset_id, version_id, "Experiment",
             "classification", "decision_tree", "y", '["x"]',
             '{"accuracy":1.0}', f"models/{model_id}/model.joblib",
             model_hash, "trusted", stamp),
        )
        connection.execute(
            "INSERT INTO ml_predictions VALUES(?,?,?,?)",
            (prediction_id, model_id, "[2]", stamp),
        )

    return database_path, projects_root, project_id


def test_archive_round_trip_preserves_resources_and_quarantines_models(tmp_path: Path) -> None:
    database_path, projects_root, project_id = make_project(tmp_path)
    archive_path = build_project_archive(project_id, database_path, projects_root)
    imported_database = tmp_path / "imported.sqlite3"
    create_catalog(imported_database)

    result = import_project_archive(
        archive_path.read_bytes(),
        imported_database,
        projects_root,
        owner_id="archive-import-user",
    )

    with sqlite3.connect(imported_database) as connection:
        owner_id = connection.execute("SELECT owner_id FROM projects").fetchone()[0]
        assert connection.execute("SELECT COUNT(*) FROM dashboards").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM analysis_runs").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM ml_predictions").fetchone()[0] == 1
        status, artifact_path = connection.execute(
            "SELECT artifact_status, artifact_path FROM ml_runs"
        ).fetchone()
    assert status == "quarantined"
    assert artifact_path.endswith(".quarantined")
    assert (projects_root / result["folder_name"] / artifact_path).is_file()
    assert result["quarantined_models"] == 1
    assert owner_id == "archive-import-user"


def test_archive_rejects_zip_path_traversal(tmp_path: Path) -> None:
    archive_path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../outside.txt", "unsafe")

    with pytest.raises(ValueError, match="unsafe path"):
        import_project_archive(
            archive_path.read_bytes(),
            tmp_path / "catalog.sqlite3",
            tmp_path / "projects",
            owner_id="archive-import-user",
        )


def test_archive_rejects_dataset_checksum_mismatch(tmp_path: Path) -> None:
    database_path, projects_root, project_id = make_project(tmp_path)
    archive_path = build_project_archive(project_id, database_path, projects_root)
    tampered = io.BytesIO()
    with zipfile.ZipFile(archive_path, "r") as original, zipfile.ZipFile(tampered, "w") as changed:
        for member in original.infolist():
            content = original.read(member.filename)
            if member.filename.startswith("payload/") and "/models/" not in member.filename:
                content += b"tampered"
            changed.writestr(member, content)

    imported_database = tmp_path / "tampered.sqlite3"
    create_catalog(imported_database)
    with pytest.raises(ValueError, match="checksum does not match"):
        import_project_archive(
            tampered.getvalue(),
            imported_database,
            tmp_path / "imported-projects",
            owner_id="archive-import-user",
        )
    with sqlite3.connect(imported_database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 0
