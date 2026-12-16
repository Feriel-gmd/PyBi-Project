import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main
from app.api import analysis as analysis_api, archive as archive_api, ml as ml_api


def test_demo_projects_are_preconfigured_private_and_idempotent(tmp_path, monkeypatch):
    database_path = tmp_path / "catalog.sqlite3"
    projects_root = tmp_path / "projects"
    monkeypatch.setattr(main, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(main, "DB_PATH", database_path)
    monkeypatch.setattr(main, "PROJECTS_ROOT", projects_root)
    monkeypatch.setattr(main, "AUTH_REQUIRED", True)
    monkeypatch.setattr(
        main,
        "get_current_user",
        lambda credentials: {"sub": credentials.credentials},
    )

    main.init_db()
    main.configure_ownership(main.db)
    analysis_api.configure(main.db, main.get_dataset, main.read_version)
    ml_api.configure(main.db, main.get_dataset, main.read_version, main.project_path)
    archive_api.configure(database_path, projects_root)

    templates = Path(__file__).resolve().parents[1] / "examples" / "datasets"
    original_files = {
        path.name: path.read_bytes()
        for path in templates.glob("*.csv")
    }

    with TestClient(main.app) as client:
        alice = {"Authorization": "Bearer alice"}
        bob = {"Authorization": "Bearer bob"}

        initialized = client.post("/api/demo-projects/initialize", headers=alice)
        assert initialized.status_code == 200
        alice_samples = initialized.json()["projects"]
        assert len(alice_samples) == 3
        assert all(sample["version_count"] == 2 for sample in alice_samples)
        assert all(sample["dashboard_count"] == 1 for sample in alice_samples)
        assert all(sample["analysis_count"] == 4 for sample in alice_samples)

        with main.db() as connection:
            ownership = connection.execute(
                "SELECT owner_id FROM projects WHERE id=?",
                (alice_samples[0]["project_id"],),
            ).fetchone()
            source_version = connection.execute(
                """SELECT v.sha256,v.relative_path,p.folder_name FROM versions v
                JOIN datasets d ON d.id=v.dataset_id
                JOIN projects p ON p.id=d.project_id
                WHERE v.dataset_id=? AND v.kind='original'""",
                (alice_samples[0]["dataset_id"],),
            ).fetchone()
        assert ownership["owner_id"] == "alice"
        copied_source = projects_root / source_version["folder_name"] / Path(
            source_version["relative_path"]
        )
        assert hashlib.sha256(copied_source.read_bytes()).hexdigest() == source_version["sha256"]

        for sample in alice_samples:
            dashboards = client.get(
                f"/api/projects/{sample['project_id']}/dashboards",
                headers=alice,
            )
            assert dashboards.status_code == 200
            panels = dashboards.json()[0]["config"]["charts"]
            assert len(panels) == 2
            for panel in panels:
                chart_config = {
                    **panel["chart_config"],
                    "version_id": panel["version_id"],
                    "filters": panel["filters"],
                    "kpis": panel["kpis"],
                }
                chart = client.post(
                    f"/api/datasets/{sample['dataset_id']}/charts",
                    headers=alice,
                    json=chart_config,
                )
                assert chart.status_code == 200
                assert chart.json()["figure"] is not None

            analytics = client.get(
                f"/api/projects/{sample['project_id']}/analytics/runs",
                headers=alice,
            )
            assert analytics.status_code == 200
            assert {run["kind"] for run in analytics.json()} == {
                "correlation",
                "pca",
                "kmeans",
                "outliers",
            }
            preparation = client.get(
                f"/api/datasets/{sample['dataset_id']}/pipeline/history",
                headers=alice,
            )
            assert preparation.status_code == 200
            assert len(preparation.json()) == 1

        repeated = client.post("/api/demo-projects/initialize", headers=alice)
        assert {item["project_id"] for item in repeated.json()["projects"]} == {
            item["project_id"] for item in alice_samples
        }

        bob_samples = client.post(
            "/api/demo-projects/initialize",
            headers=bob,
        ).json()["projects"]
        assert len(bob_samples) == 3
        assert {item["project_id"] for item in bob_samples}.isdisjoint(
            {item["project_id"] for item in alice_samples}
        )

        retail = next(item for item in alice_samples if item["dataset_name"] == "Retail Sales")
        alice_rename = client.patch(
            f"/api/projects/{retail['project_id']}",
            headers=alice,
            json={"name": "Alice's Retail Copy"},
        )
        assert alice_rename.status_code == 200
        custom_version = client.post(
            f"/api/datasets/{retail['dataset_id']}/versions",
            headers=alice,
            json={
                "description": "Alice's additional version",
                "operations": [
                    {"operation": "drop_duplicates", "params": {"keep": "last"}}
                ],
            },
        )
        assert custom_version.status_code == 201

        bob_retail = next(
            item for item in bob_samples if item["dataset_name"] == "Retail Sales"
        )
        bob_project = client.get(
            f"/api/projects/{bob_retail['project_id']}",
            headers=bob,
        )
        bob_dataset = client.get(
            f"/api/projects/{bob_retail['project_id']}/datasets",
            headers=bob,
        )
        assert bob_project.json()["name"] == "Demo - Retail Sales"
        assert bob_dataset.json()[0]["version_count"] == 2
        assert all(
            (templates / filename).read_bytes() == contents
            for filename, contents in original_files.items()
        )
