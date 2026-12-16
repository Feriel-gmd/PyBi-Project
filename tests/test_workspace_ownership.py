import hashlib

from fastapi.testclient import TestClient

import app.main as main


def test_workspace_api_requires_auth_and_scopes_projects(tmp_path, monkeypatch):
    database_path = tmp_path / "catalog.sqlite3"
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(main, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", database_path)
    monkeypatch.setattr(main, "PROJECTS_ROOT", projects_root)
    monkeypatch.setattr(main, "AUTH_REQUIRED", True)
    monkeypatch.setattr(main, "get_current_user", lambda credentials: {"sub": credentials.credentials})

    main.init_db()
    main.configure_ownership(main.db)

    with TestClient(main.app) as client:
        assert client.get("/api/projects").status_code == 401

        alice = {"Authorization": "Bearer alice"}
        bob = {"Authorization": "Bearer bob"}
        created = client.post("/api/projects", headers=alice, json={"name": "Alice project"})
        assert created.status_code == 201
        project_id = created.json()["id"]

        assert [project["id"] for project in client.get("/api/projects", headers=alice).json()] == [project_id]
        assert client.get("/api/projects", headers=bob).json() == []
        assert client.get(f"/api/projects/{project_id}", headers=bob).status_code == 404


def test_local_test_mode_allows_workspace_without_login(tmp_path, monkeypatch):
    database_path = tmp_path / "catalog.sqlite3"
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(main, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", database_path)
    monkeypatch.setattr(main, "PROJECTS_ROOT", projects_root)
    monkeypatch.setattr(main, "AUTH_REQUIRED", False)

    main.init_db()
    main.configure_ownership(main.db)

    with TestClient(main.app) as client:
        assert client.get("/").status_code == 200
        created = client.post("/api/projects", json={"name": "Local test project"})
        assert created.status_code == 201
        assert len(client.get("/api/projects").json()) == 1


def test_project_archive_and_run_history_are_owner_scoped(tmp_path, monkeypatch):
    database_path = tmp_path / "catalog.sqlite3"
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(main, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", database_path)
    monkeypatch.setattr(main, "PROJECTS_ROOT", projects_root)
    monkeypatch.setattr(main, "AUTH_REQUIRED", True)
    monkeypatch.setattr(main, "get_current_user", lambda credentials: {"sub": credentials.credentials})

    main.init_db()
    main.configure_ownership(main.db)
    from app.api import analysis as analysis_api, archive as archive_api, ml as ml_api

    analysis_api.configure(main.db, main.get_dataset, main.read_version)
    ml_api.configure(main.db, main.get_dataset, main.read_version, main.project_path)
    archive_api.configure(database_path, projects_root)

    with TestClient(main.app) as client:
        alice = {"Authorization": "Bearer alice"}
        bob = {"Authorization": "Bearer bob"}
        created = client.post("/api/projects", headers=alice, json={"name": "Private project"})
        assert created.status_code == 201
        project_id = created.json()["id"]
        with main.db() as connection:
            folder_name = connection.execute(
                "SELECT folder_name FROM projects WHERE id=?",
                (project_id,),
            ).fetchone()["folder_name"]
        model_artifact = projects_root / folder_name / "models" / "model-id" / "model.joblib"
        model_artifact.parent.mkdir(parents=True)
        model_artifact.write_bytes(b"test model artifact")
        artifact_hash = hashlib.sha256(model_artifact.read_bytes()).hexdigest()

        with main.db() as connection:
            connection.execute(
                """INSERT INTO analysis_runs(
                    id,project_id,dataset_id,version_id,kind,result_json,created_at
                ) VALUES(?,?,?,?,?,?,?)""",
                ("analysis-id", project_id, "dataset-id", "version-id", "summary", "{}", "stamp"),
            )
            connection.execute(
                """INSERT INTO ml_runs(
                    id,project_id,dataset_id,version_id,name,task,algorithm,target,
                    features_json,metrics_json,artifact_path,artifact_sha256,artifact_status,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                ("model-id", project_id, "dataset-id", "version-id", "model", "classification",
                 "tree", "target", "[]", "{}", "models/model-id/model.joblib", artifact_hash,
                 "quarantined", "stamp"),
            )

        assert client.get(
            f"/api/projects/{project_id}/archive",
            headers=bob,
        ).status_code == 404
        assert client.get(
            f"/api/projects/{project_id}/analytics/runs",
            headers=bob,
        ).status_code == 404
        assert client.get(
            f"/api/projects/{project_id}/ml/runs",
            headers=bob,
        ).status_code == 404
        assert client.post(
            "/api/ml/runs/model-id/predict",
            headers=bob,
            json={"rows": [{"target": 1}]},
        ).status_code == 404

        archive = client.get(f"/api/projects/{project_id}/archive", headers=alice)
        assert archive.status_code == 200
        assert archive.headers["content-type"].startswith("application/zip")
        assert client.get(
            f"/api/projects/{project_id}/analytics/runs",
            headers=alice,
        ).status_code == 200
        assert client.get(
            f"/api/projects/{project_id}/ml/runs",
            headers=alice,
        ).status_code == 200
        assert client.post(
            "/api/ml/runs/model-id/predict",
            headers=alice,
            json={"rows": [{"target": 1}]},
        ).status_code == 423
