"""Calculations shared by exploratory and advanced analysis routes."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.services.schema_utils import build_schema, infer_semantic_type


def version_diff(left: pd.DataFrame, right: pd.DataFrame) -> dict[str, Any]:
    left_columns = set(map(str, left.columns))
    right_columns = set(map(str, right.columns))
    return {
        "left": {"rows": int(len(left)), "columns": len(left_columns)},
        "right": {"rows": int(len(right)), "columns": len(right_columns)},
        "added_columns": sorted(right_columns - left_columns),
        "removed_columns": sorted(left_columns - right_columns),
        "shared_columns": sorted(left_columns & right_columns),
        "row_delta": int(len(right) - len(left)),
    }


def exploratory_summary(frame: pd.DataFrame) -> dict[str, Any]:
    fields = build_schema(frame)
    numeric_columns: list[str] = []
    categorical_columns: list[str] = []
    datetime_columns: list[str] = []
    distributions: dict[str, dict[str, Any]] = {}
    category_options: dict[str, list[str]] = {}

    for column in frame.columns[:40]:
        series = frame[column]
        name = str(column)
        semantic = infer_semantic_type(series)

        if semantic == "numerical" and series.nunique(dropna=True) > 1:
            values = pd.to_numeric(series, errors="coerce").dropna()
            bin_count = min(16, max(4, int(values.nunique() ** 0.5)))
            cut_values, edges = pd.cut(
                values,
                bins=bin_count,
                retbins=True,
                duplicates="drop",
            )
            counts = cut_values.value_counts(sort=False).tolist()
            numeric_columns.append(name)
            distributions[name] = {
                "kind": "numeric",
                "labels": [
                    f"{edges[index]:.3g}–{edges[index + 1]:.3g}"
                    for index in range(len(edges) - 1)
                ],
                "values": [int(value) for value in counts],
            }
        else:
            if semantic == "datetime":
                datetime_columns.append(name)
            elif semantic == "numerical":
                numeric_columns.append(name)
            else:
                categorical_columns.append(name)
            top_values = (
                series.astype("string")
                .fillna("(missing)")
                .value_counts()
                .head(12)
            )
            if semantic == "categorical":
                category_options[name] = [
                    str(value) for value in series.astype("string").fillna("(Missing)").value_counts().head(100).index
                ]
            distributions[name] = {
                "kind": "category",
                "labels": [str(value) for value in top_values.index],
                "values": [int(value) for value in top_values.values],
            }

    correlations: dict[str, dict[str, float]] = {}
    if len(numeric_columns) > 1:
        correlations = (
            frame[numeric_columns[:20]]
            .corr(numeric_only=True)
            .round(3)
            .fillna(0)
            .to_dict()
        )

    return {
        "rows": int(len(frame)),
        "fields": fields,
        "numeric_columns": numeric_columns,
        "categorical_columns": categorical_columns,
        "datetime_columns": datetime_columns,
        "distributions": distributions,
        "category_options": category_options,
        "correlations": correlations,
    }


def run_advanced_analysis(
    frame: pd.DataFrame,
    method: str,
    features: list[str],
    parameters: dict[str, Any],
) -> dict[str, Any]:
    """Run bounded, numeric-only analysis on a selected dataset version."""
    method = method.lower()
    if features:
        unavailable = set(features) - set(frame.columns)
        if unavailable:
            raise ValueError("One or more selected columns are unavailable in this version.")
        numeric = frame[features].select_dtypes(include=["number"])
    else:
        numeric = frame.select_dtypes(include=["number"])

    if numeric.empty:
        raise ValueError("Choose at least one numeric feature.")
    numeric = numeric.replace([np.inf, -np.inf], np.nan).dropna(axis=1, how="all").dropna()
    if len(numeric) > 10000:
        numeric = numeric.sample(10000, random_state=42)
    if numeric.empty:
        raise ValueError("The selected features have no complete numeric rows.")

    result: dict[str, Any] = {
        "method": method,
        "rows_used": int(len(numeric)),
        "features": list(numeric.columns),
    }

    if method == "correlation":
        result["matrix"] = numeric.corr().round(4).fillna(0).to_dict()
    elif method == "pca":
        from sklearn.decomposition import PCA
        from sklearn.preprocessing import StandardScaler

        scaled = StandardScaler().fit_transform(numeric)
        requested = int(parameters.get("components", 2))
        component_count = max(1, min(requested, scaled.shape[1], scaled.shape[0]))
        model = PCA(n_components=component_count, random_state=42)
        coordinates = model.fit_transform(scaled)
        result.update(
            {
                "components": int(model.n_components_),
                "explained_variance": [
                    round(float(value), 5)
                    for value in model.explained_variance_ratio_
                ],
                "coordinates": [
                    [round(float(value), 5) for value in row]
                    for row in coordinates[:500]
                ],
                "sampled_rows": min(500, len(coordinates)),
            }
        )
    elif method == "kmeans":
        from sklearn.cluster import KMeans
        from sklearn.preprocessing import StandardScaler

        requested = int(parameters.get("clusters", 3))
        cluster_count = max(2, min(10, requested, len(numeric)))
        model = KMeans(n_clusters=cluster_count, random_state=42, n_init=10)
        labels = model.fit_predict(StandardScaler().fit_transform(numeric))
        result.update(
            {
                "clusters": int(model.n_clusters),
                "counts": {
                    str(int(label)): int(count)
                    for label, count in pd.Series(labels)
                    .value_counts()
                    .sort_index()
                    .items()
                },
                "inertia": round(float(model.inertia_), 4),
            }
        )
    elif method == "outliers":
        from sklearn.ensemble import IsolationForest

        model = IsolationForest(
            contamination="auto",
            random_state=42,
            n_estimators=100,
        )
        labels = model.fit_predict(numeric)
        outlier_rows = np.flatnonzero(labels == -1)
        result.update(
            {
                "outliers": int(len(outlier_rows)),
                "inliers": int((labels == 1).sum()),
                "outlier_rows": outlier_rows[:300].tolist(),
            }
        )
    else:
        raise ValueError("Choose correlation, pca, kmeans, or outliers.")

    return result
