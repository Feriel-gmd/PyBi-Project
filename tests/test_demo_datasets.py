"""Integrity and relationship checks for packaged educational source datasets."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from app.main import parse_upload
from app.services.demo_projects import DEMO_DEFINITIONS, PROJECT_ROOT
from app.services.visualization import build_chart


DATA_ROOT = Path(__file__).resolve().parents[1] / "examples" / "datasets"

EXPECTED_SHA256 = {
    "olist_customers_dataset.csv": "983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2",
    "olist_order_items_dataset.csv": "0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279",
    "olist_order_payments_dataset.csv": "4f713964f2815dbbaa40b9488268c55aac3627bfce5aa96cf58d1f3616de3cc0",
    "olist_order_reviews_dataset.csv": "012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7",
    "olist_orders_dataset.csv": "8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf",
    "olist_products_dataset.csv": "3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc",
    "olist_sellers_dataset.csv": "1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e",
    "product_category_name_translation.csv": "a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278",
    "bank-additional-full.csv": "74adfc578bf77a7ff4bb1ba4a9f8709d9e3c6907342959c2c8416847e0afb4d8",
    "ai4i2020.csv": "dc6630cd9b1f0f853922fad78a1b6436570d3f1ec863f1dd5c4340ac56bc8a8e",
}


def test_packaged_source_files_match_documented_hashes() -> None:
    for filename, expected in EXPECTED_SHA256.items():
        digest = hashlib.sha256((DATA_ROOT / filename).read_bytes()).hexdigest()
        assert digest == expected, filename


def test_bank_and_ai4i_dimensions_targets_and_quality_facts() -> None:
    bank = pd.read_csv(DATA_ROOT / "bank-additional-full.csv", sep=";")
    assert bank.shape == (41_188, 21)
    assert bank["y"].dropna().unique().tolist() == ["no", "yes"]
    assert bank.isna().sum().sum() == 0
    assert bank.duplicated().sum() == 12
    assert {"duration", "campaign", "y"}.issubset(bank.columns)

    ai4i = pd.read_csv(DATA_ROOT / "ai4i2020.csv")
    assert ai4i.shape == (10_000, 14)
    assert ai4i["Machine failure"].isin([0, 1]).all()
    assert ai4i.isna().sum().sum() == 0
    assert ai4i.duplicated().sum() == 0
    assert {"TWF", "HDF", "PWF", "OSF", "RNF"}.issubset(ai4i.columns)


def test_olist_table_schemas_and_shared_keys() -> None:
    customers = pd.read_csv(DATA_ROOT / "olist_customers_dataset.csv", dtype=str)
    orders = pd.read_csv(DATA_ROOT / "olist_orders_dataset.csv", dtype=str)
    items = pd.read_csv(DATA_ROOT / "olist_order_items_dataset.csv", dtype=str)
    payments = pd.read_csv(DATA_ROOT / "olist_order_payments_dataset.csv", dtype=str)
    reviews = pd.read_csv(DATA_ROOT / "olist_order_reviews_dataset.csv", dtype=str)
    products = pd.read_csv(DATA_ROOT / "olist_products_dataset.csv", dtype=str)
    sellers = pd.read_csv(DATA_ROOT / "olist_sellers_dataset.csv", dtype=str)

    assert customers.shape == (99_441, 5)
    assert orders.shape == (99_441, 8)
    assert items.shape == (112_650, 7)
    assert payments.shape == (103_886, 5)
    assert reviews.shape == (99_224, 7)
    assert products.shape == (32_951, 9)
    assert sellers.shape == (3_095, 4)

    assert customers["customer_id"].is_unique
    assert orders["order_id"].is_unique
    assert orders["customer_id"].isin(customers["customer_id"]).all()
    assert items["order_id"].isin(orders["order_id"]).all()
    assert items["product_id"].isin(products["product_id"]).all()
    assert items["seller_id"].isin(sellers["seller_id"]).all()
    assert items["order_id"].duplicated().any()
    assert payments["order_id"].duplicated().any()
    assert reviews["order_id"].duplicated().any()


def test_gallery_dashboard_configs_render_varied_chart_types() -> None:
    cache: dict[str, pd.DataFrame] = {}
    rendered_types: dict[str, set[str]] = {}
    for project in DEMO_DEFINITIONS:
        rendered_types[project["key"]] = set()
        for panel in project["charts"]:
            filename = panel["dataset_file"]
            if filename not in cache:
                cache[filename] = parse_upload(
                    filename,
                    (PROJECT_ROOT / "examples" / "datasets" / filename).read_bytes(),
                )[0]
            result = build_chart(cache[filename], panel["chart_config"])
            assert result["figure"]
            rendered_types[project["key"]].add(panel["chart_config"]["chart_type"])

    assert rendered_types["retail-sales"] == {"bar", "line", "donut", "histogram"}
    assert rendered_types["student-performance"] == {"donut", "bar", "histogram"}
    assert rendered_types["industrial-sensors"] == {"scatter", "box", "heatmap", "histogram"}
