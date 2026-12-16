"""Regression tests for semantic field inference, profiling stats, and type correction."""

from __future__ import annotations

import importlib
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.services.schema_utils import infer_semantic_type


def test_infer_semantic_type_distinguishes_numeric_categorical_and_datetime() -> None:
    assert infer_semantic_type(pd.Series([10, 20, 30])) == "numerical"
    assert infer_semantic_type(pd.Series([1.5, 2.5, None])) == "numerical"
    assert infer_semantic_type(pd.Series(["2024-01-01", "2024-02-15", "2024-03-20"])) == "datetime"
    assert infer_semantic_type(pd.Series(["2020", "2021", "2022"])) == "categorical"
    assert infer_semantic_type(pd.Series(["North", "South", "East"])) == "categorical"
    assert infer_semantic_type(pd.Series([True, False, True])) == "categorical"


def test_profile_and_type_correction_round_trip(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYBI_HOME", str(tmp_path))
    import app.main as main_module

    main_module = importlib.reload(main_module)
    monkeypatch.setattr(
        main_module,
        "get_current_user",
        lambda credentials: {"sub": credentials.credentials},
    )
    client = TestClient(main_module.app, headers={"Authorization": "Bearer test-user"})

    csv_bytes = (
        b"order_date,amount,region,zip_code\n"
        b"2026-01-05,100.5,North,10001\n"
        b"2026-01-12,200.0,North,10002\n"
        b"not-a-date,150.0,South,10003\n"
        b"2026-02-01,250.5,East,10004\n"
    )
    preview = client.post(
        "/api/import/preview",
        files={"file": ("orders.csv", csv_bytes, "text/csv")},
    )
    assert preview.status_code == 200
    preview_data = preview.json()
    by_name = {col["name"]: col for col in preview_data["schema"]}
    assert by_name["order_date"]["semantic_type"] == "datetime"
    assert by_name["amount"]["semantic_type"] == "numerical"
    assert by_name["region"]["semantic_type"] == "categorical"

    confirmed = client.post(
        "/api/import/confirm",
        json={"tokens": [preview_data["token"]], "project_name": "Retail Test"},
    )
    assert confirmed.status_code == 201
    dataset_id = confirmed.json()["datasets"][0]["id"]

    profile = client.get(f"/api/datasets/{dataset_id}/profile")
    assert profile.status_code == 200
    profile_data = profile.json()
    assert profile_data["rows"] == 4
    assert profile_data["columns"] == 4
    assert profile_data["type_counts"] == {"numerical": 2, "categorical": 1, "datetime": 1}

    fields = {field["name"]: field for field in profile_data["fields"]}
    assert fields["amount"]["std"] is not None
    assert fields["order_date"]["invalid_dates"] == 1
    assert fields["order_date"]["min_date"].startswith("2026-01-05")
    assert fields["region"]["top_value"] == "North"
    assert fields["region"]["top_count"] == 2

    # Correct zip_code from numerical to string, and order_date to datetime, preserving v1 original.
    corrected = client.post(
        f"/api/datasets/{dataset_id}/versions",
        json={
            "description": "Correct zip_code and order_date types",
            "operations": [
                {"operation": "cast_type", "column": "zip_code", "params": {"target": "string", "errors": "coerce"}},
                {"operation": "cast_type", "column": "order_date", "params": {"target": "datetime", "errors": "coerce"}},
            ],
        },
    )
    assert corrected.status_code == 201

    updated_profile = client.get(f"/api/datasets/{dataset_id}/profile").json()
    updated_fields = {field["name"]: field for field in updated_profile["fields"]}
    assert updated_fields["zip_code"]["semantic_type"] == "categorical"
    assert updated_fields["order_date"]["semantic_type"] == "datetime"
    assert updated_fields["order_date"]["type"].startswith("datetime64")

    versions = client.get(f"/api/datasets/{dataset_id}/versions").json()
    assert len(versions) == 2
    assert versions[1]["kind"] == "original"
