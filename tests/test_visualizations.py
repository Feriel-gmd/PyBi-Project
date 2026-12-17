"""Regression tests for interactive Plotly visualization generation and validation."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def viz_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    import app.main as main_module

    monkeypatch.setattr(main_module, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(main_module, "DB_PATH", tmp_path / "catalog.sqlite3")
    monkeypatch.setattr(main_module, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(main_module, "get_current_user", lambda credentials: {"sub": credentials.credentials})
    main_module.init_db()
    main_module.configure_ownership(main_module.db)
    from app.api import analysis as analysis_api
    analysis_api.configure(main_module.db, main_module.get_dataset, main_module.read_version)
    headers = {"Authorization": "Bearer test-user"}
    client = TestClient(main_module.app)

    csv_bytes = (
        b"date,category,sales,profit,negative_delta\n"
        b"2026-01-01,Retail,120.0,30.0,-5.0\n"
        b"2026-01-02,Retail,180.0,45.0,10.0\n"
        b"2026-01-03,Online,240.0,60.0,15.0\n"
        b"2026-01-04,Online,300.0,90.0,-2.0\n"
    )
    preview = client.post(
        "/api/import/preview",
        headers=headers,
        files={"file": ("sales.csv", csv_bytes, "text/csv")},
    ).json()
    confirmed = client.post(
        "/api/import/confirm",
        headers=headers,
        json={"tokens": [preview["token"]], "project_name": "Viz Test"},
    ).json()
    dataset_id = confirmed["datasets"][0]["id"]
    return client, dataset_id, headers


def test_plotly_asset_and_eda_fields(viz_client) -> None:
    client, dataset_id, headers = viz_client

    js_res = client.get("/assets/plotly.js")
    assert js_res.status_code == 200
    assert "javascript" in js_res.headers["content-type"]
    assert len(js_res.content) > 100_000

    eda = client.get(f"/api/datasets/{dataset_id}/eda", headers=headers).json()
    assert "date" in eda["datetime_columns"]
    assert set(eda["numeric_columns"]) == {"sales", "profit", "negative_delta"}
    assert "category" in eda["categorical_columns"]
    assert {field["name"]: field["semantic_type"] for field in eda["fields"]}["date"] == "datetime"


def test_all_seven_chart_types_and_display_settings(viz_client) -> None:
    client, dataset_id, headers = viz_client

    requests = [
        {
            "chart_type": "bar",
            "x": "category",
            "y": "sales",
            "aggregation": "sum",
            "title": "Total Sales",
            "x_label": "Channel",
            "y_label": "USD",
            "show_legend": False,
        },
        {
            "chart_type": "line",
            "x": "date",
            "y": "profit",
            "aggregation": "mean",
        },
        {
            "chart_type": "pie",
            "x": "category",
            "y": "sales",
            "aggregation": "sum",
        },
        {
            "chart_type": "scatter",
            "x": "sales",
            "y": "profit",
            "color": "category",
        },
        {
            "chart_type": "histogram",
            "x": "sales",
            "bins": 6,
        },
        {
            "chart_type": "box",
            "x": "category",
            "y": "profit",
        },
        {
            "chart_type": "heatmap",
            "columns": ["sales", "profit"],
        },
    ]

    expected_traces = {
        "bar": "bar",
        "line": "scatter",
        "pie": "pie",
        "scatter": "scatter",
        "histogram": "histogram",
        "box": "box",
        "heatmap": "heatmap",
    }

    for payload in requests:
        response = client.post(f"/api/datasets/{dataset_id}/charts", headers=headers, json=payload)
        assert response.status_code == 200, payload
        body = response.json()
        assert body["summary"]["chart_type"] == payload["chart_type"]
        assert body["figure"]["data"][0]["type"] == expected_traces[payload["chart_type"]]

    bar_fig = client.post(f"/api/datasets/{dataset_id}/charts", headers=headers, json=requests[0]).json()["figure"]
    assert bar_fig["layout"]["title"]["text"] == "Total Sales"
    assert bar_fig["layout"]["xaxis"]["title"]["text"] == "Channel"
    assert bar_fig["layout"]["yaxis"]["title"]["text"] == "USD"
    assert bar_fig["layout"]["showlegend"] is False


def test_chart_validation_guides_incompatible_selections(viz_client) -> None:
    client, dataset_id, headers = viz_client

    bad_hist = client.post(
        f"/api/datasets/{dataset_id}/charts",
        headers=headers,
        json={"chart_type": "histogram", "x": "category"},
    )
    assert bad_hist.status_code == 422
    assert "numerical" in bad_hist.json()["detail"].lower()

    bad_scatter = client.post(
        f"/api/datasets/{dataset_id}/charts",
        headers=headers,
        json={"chart_type": "scatter", "x": "sales", "y": "category"},
    )
    assert bad_scatter.status_code == 422

    bad_pie = client.post(
        f"/api/datasets/{dataset_id}/charts",
        headers=headers,
        json={"chart_type": "pie", "x": "category", "y": "negative_delta", "aggregation": "min"},
    )
    assert bad_pie.status_code == 422
    assert "negative" in bad_pie.json()["detail"].lower()

    bad_heatmap = client.post(
        f"/api/datasets/{dataset_id}/charts",
        headers=headers,
        json={"chart_type": "heatmap", "columns": ["sales"]},
    )
    assert bad_heatmap.status_code == 422


def test_filters_kpis_chart_and_filtered_export_share_rows(viz_client) -> None:
    client, dataset_id, headers = viz_client
    filters = [
        {"column": "category", "kind": "categorical", "values": ["Online"]},
        {"column": "sales", "kind": "numerical", "min": 240, "max": 300},
        {"column": "date", "kind": "datetime", "start": "2026-01-03", "end": "2026-01-04"},
    ]
    response = client.post(
        f"/api/datasets/{dataset_id}/charts",
        headers=headers,
        json={
            "chart_type": "bar",
            "x": "category",
            "y": "sales",
            "aggregation": "sum",
            "filters": filters,
            "kpis": [
                {"column": "sales", "aggregation": "sum"},
                {"column": None, "aggregation": "count"},
            ],
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["filtered_rows"] == 2
    assert [item["value"] for item in result["kpis"]] == [540.0, 2]
    assert result["figure"]["data"][0]["y"] == [540.0]
    assert {row["category"] for row in result["sample"]} == {"Online"}

    exported = client.post(
        f"/api/datasets/{dataset_id}/filtered-export",
        headers=headers,
        json={"filters": filters},
    )
    assert exported.status_code == 200
    assert b"240.0" in exported.content and b"300.0" in exported.content
    assert b"120.0" not in exported.content


def test_empty_and_invalid_filter_selections_are_handled(viz_client) -> None:
    client, dataset_id, headers = viz_client
    empty = client.post(
        f"/api/datasets/{dataset_id}/charts",
        headers=headers,
        json={
            "chart_type": "histogram",
            "x": "sales",
            "filters": [{"column": "category", "kind": "categorical", "values": ["Missing"]}],
        },
    )
    assert empty.status_code == 200
    assert empty.json()["filtered_rows"] == 0
    assert empty.json()["figure"] is None
    assert empty.json()["empty_message"]

    invalid = client.post(
        f"/api/datasets/{dataset_id}/charts",
        headers=headers,
        json={
            "chart_type": "histogram",
            "x": "sales",
            "filters": [{"column": "sales", "kind": "numerical", "min": 500, "max": 100}],
        },
    )
    assert invalid.status_code == 422


def test_saved_report_groups_edits_reorders_and_removes_charts(viz_client) -> None:
    client, dataset_id, headers = viz_client
    project_id = client.get("/api/projects", headers=headers).json()[0]["id"]

    def save(chart_type: str, x: str, y: str | None):
        return client.post(
            "/api/dashboards",
            headers=headers,
            json={
                "project_id": project_id,
                "name": "Sales report",
                "config": {
                    "dataset_id": dataset_id,
                    "version_id": None,
                    "chart_config": {"chart_type": chart_type, "x": x, "y": y, "aggregation": "sum"},
                    "filters": [],
                    "kpis": [],
                },
            },
        )

    first = save("bar", "category", "sales")
    second = save("line", "date", "sales")
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    dashboard_id = first.json()["id"]
    assert second.json()["panel_count"] == 2

    listed = client.get(f"/api/dashboards/{dashboard_id}", headers=headers).json()
    assert [chart["chart_config"]["chart_type"] for chart in listed["config"]["charts"]] == ["bar", "line"]

    report_plan = {
        "slides": [{
            "title": "Sales overview",
            "notes": "Saved selections survive reload.",
            "panels": [{
                "index": 0,
                "include_chart": True,
                "include_kpis": False,
                "include_details": True,
            }],
        }],
    }
    saved_report = client.put(
        f"/api/dashboards/{dashboard_id}/report",
        headers=headers,
        json=report_plan,
    )
    assert saved_report.status_code == 200
    reopened = client.get(f"/api/dashboards/{dashboard_id}", headers=headers).json()
    assert reopened["config"]["report"]["slides"][0]["title"] == "Sales overview"
    assert reopened["config"]["report"]["slides"][0]["panels"] == report_plan["slides"][0]["panels"]
    other_user = client.get(f"/api/dashboards/{dashboard_id}", headers={"Authorization": "Bearer another-user"})
    assert other_user.status_code in {403, 404}

    reordered = client.put(
        f"/api/dashboards/{dashboard_id}/charts/order",
        headers=headers,
        json={"order": [1, 0]},
    )
    assert reordered.status_code == 200
    edited = client.patch(
        f"/api/dashboards/{dashboard_id}/charts/0",
        headers=headers,
        json={
            "dataset_id": dataset_id,
            "chart_config": {"chart_type": "histogram", "x": "sales"},
            "filters": [],
            "kpis": [],
        },
    )
    assert edited.status_code == 200
    current = client.get(f"/api/dashboards/{dashboard_id}", headers=headers).json()
    assert current["config"]["charts"][0]["chart_config"]["chart_type"] == "histogram"

    removed = client.delete(f"/api/dashboards/{dashboard_id}/charts/1", headers=headers)
    assert removed.status_code == 200
    assert removed.json()["panel_count"] == 1


def test_three_source_demo_domains_load_and_chart_without_code_changes(viz_client) -> None:
    client, _, headers = viz_client
    project_id = client.get("/api/projects", headers=headers).json()[0]["id"]
    demo_root = Path(__file__).resolve().parents[1] / "examples" / "datasets"
    examples = [
        ("olist_order_items_dataset.csv", "seller_id", "price"),
        ("bank-additional-full.csv", "job", "age"),
        ("ai4i2020.csv", "Type", "Torque [Nm]"),
    ]

    for filename, category, metric in examples:
        content = (demo_root / filename).read_bytes()
        preview = client.post(
            "/api/import/preview",
            headers=headers,
            files={"file": (filename, content, "text/csv")},
        )
        assert preview.status_code == 200
        imported = client.post(
            "/api/import/confirm",
            headers=headers,
            json={"tokens": [preview.json()["token"]], "project_id": project_id},
        )
        assert imported.status_code == 201
        dataset_id = imported.json()["datasets"][0]["id"]

        eda = client.get(f"/api/datasets/{dataset_id}/eda", headers=headers)
        assert eda.status_code == 200
        fields = {item["name"]: item["semantic_type"] for item in eda.json()["fields"]}
        assert category in fields
        assert fields[metric] == "numerical"

        chart = client.post(
            f"/api/datasets/{dataset_id}/charts",
            headers=headers,
            json={"chart_type": "bar", "x": category, "y": metric, "aggregation": "mean"},
        )
        assert chart.status_code == 200, filename
