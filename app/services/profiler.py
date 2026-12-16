"""Dataset profiling metrics and automatic visual summaries."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.services.preparation import visualization_summary
from app.services.schema_utils import infer_semantic_type


def _column_profile(name: Any, series: pd.Series, row_count: int) -> dict[str, Any]:
    semantic_type = infer_semantic_type(series)
    blank_mask = series.astype("string").str.strip().eq("").fillna(False)
    missing_mask = series.isna() | blank_mask
    present = series.loc[~missing_mask]
    unique_count = int(present.nunique(dropna=True))
    frequencies_for_check = present.astype("string").value_counts()
    top_ratio = float(frequencies_for_check.iloc[0] / len(present)) if len(present) and len(frequencies_for_check) else 0

    profile: dict[str, Any] = {
        "name": str(name),
        "type": str(series.dtype),
        "semantic_type": semantic_type,
        "missing": int(missing_mask.sum()),
        "missing_percent": round(int(missing_mask.sum()) / max(row_count, 1) * 100, 2),
        "unique": unique_count,
        "cardinality_percent": round(unique_count / max(len(present), 1) * 100, 2),
        "constant": bool(len(present) and unique_count == 1),
        "near_constant": bool(unique_count > 1 and top_ratio >= 0.98),
        "invalid_count": 0,
        "consistency_warnings": [],
    }

    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        profile.update(_numeric_profile(present))
    elif semantic_type == "datetime":
        profile.update(_date_profile(series, present))
    else:
        profile.update(_categorical_profile(present))
    return profile


def _numeric_profile(present: pd.Series) -> dict[str, Any]:
    values = pd.to_numeric(present, errors="coerce")
    non_finite_count = int((~np.isfinite(values)).sum())
    values = values[np.isfinite(values)]
    if values.empty:
        stats = {key: None for key in ("mean", "median", "std", "min", "max", "q1", "q3", "iqr", "lower_fence", "upper_fence")}
        outliers = 0
    else:
        q1, median, q3 = (float(value) for value in values.quantile([0.25, 0.5, 0.75]))
        spread = q3 - q1
        lower_fence, upper_fence = q1 - 1.5 * spread, q3 + 1.5 * spread
        outliers = int(((values < lower_fence) | (values > upper_fence)).sum())
        stats = {
            "mean": round(float(values.mean()), 4),
            "median": round(median, 4),
            "std": round(float(values.std()), 4) if len(values) > 1 else None,
            "min": float(values.min()),
            "max": float(values.max()),
            "q1": round(q1, 4),
            "q3": round(q3, 4),
            "iqr": round(spread, 4),
            "lower_fence": round(lower_fence, 4),
            "upper_fence": round(upper_fence, 4),
        }
    return {
        **stats,
        "invalid_count": non_finite_count,
        "outlier_count": outliers,
        "outlier_percent": round(outliers / max(len(values), 1) * 100, 2),
        "consistency_warnings": [f"{non_finite_count} non-finite numeric value(s)"] if non_finite_count else [],
    }


def _date_profile(series: pd.Series, present: pd.Series) -> dict[str, Any]:
    dates = pd.to_datetime(series, errors="coerce")
    invalid_dates = int((present.notna() & dates.loc[present.index].isna()).sum())
    return {
        "invalid_count": invalid_dates,
        "invalid_dates": invalid_dates,
        "min_date": dates.min().isoformat() if dates.notna().any() else None,
        "max_date": dates.max().isoformat() if dates.notna().any() else None,
        "consistency_warnings": [],
    }


def _categorical_profile(present: pd.Series) -> dict[str, Any]:
    text_values = present.astype("string")
    whitespace_count = int(text_values.ne(text_values.str.strip()).sum())
    case_variants = int(sum(
        max(0, group.nunique() - 1)
        for _, group in text_values.groupby(text_values.str.strip().str.casefold())
    ))
    numeric_like = pd.to_numeric(present, errors="coerce")
    numeric_ratio = float(numeric_like.notna().mean()) if len(present) else 0
    invalid_numeric = int(numeric_like.isna().sum()) if 0.8 <= numeric_ratio < 1 else 0
    frequencies = text_values.value_counts()
    warnings = []
    if whitespace_count:
        warnings.append(f"{whitespace_count} value(s) contain leading or trailing spaces")
    if case_variants:
        warnings.append(f"{case_variants} case variant(s) may represent duplicate categories")
    if invalid_numeric:
        warnings.append(f"{invalid_numeric} value(s) are not numeric in a mostly numeric column")
    return {
        "invalid_count": invalid_numeric,
        "consistency_warnings": warnings,
        "frequencies": [
            {"value": str(value), "count": int(count)}
            for value, count in frequencies.head(12).items()
        ],
        "top_value": str(frequencies.index[0]) if not frequencies.empty else None,
        "top_count": int(frequencies.iloc[0]) if not frequencies.empty else 0,
    }


def _date_charts(fields: list[dict[str, Any]], frame: pd.DataFrame) -> list[dict[str, Any]]:
    charts = []
    for field in fields:
        if field["semantic_type"] != "datetime":
            continue
        dates = pd.to_datetime(frame[field["name"]], errors="coerce").dropna()
        if dates.empty:
            continue
        monthly = dates.dt.to_period("M").value_counts().sort_index().tail(24)
        charts.append({
            "column": field["name"],
            "labels": [str(period) for period in monthly.index],
            "counts": [int(value) for value in monthly.values],
        })
        if len(charts) == 4:
            break
    return charts


def _correlation_chart(fields: list[dict[str, Any]], frame: pd.DataFrame) -> dict[str, Any] | None:
    names = [field["name"] for field in fields if field["semantic_type"] == "numerical"][:12]
    if len(names) < 2:
        return None
    correlation = frame[names].corr(numeric_only=True).fillna(0)
    return {
        "columns": names,
        "matrix": [
            [round(float(correlation.loc[left, right]), 3) for right in names]
            for left in names
        ],
    }


def profile_dataset_frame(
    frame: pd.DataFrame,
    *,
    version_id: str,
    artifact_path: Path,
) -> dict[str, Any]:
    """Compute dataset quality indicators and bounded visual data for one version."""
    fields = [_column_profile(name, frame[name], len(frame)) for name in frame.columns]
    cells = max(int(frame.size), 1)
    missing = sum(field["missing"] for field in fields)
    duplicate_rows = int(frame.duplicated().sum()) if len(frame.columns) else 0
    invalid_values = sum(field["invalid_count"] for field in fields)
    consistency_warnings = sum(len(field["consistency_warnings"]) for field in fields)
    missing_percent = round(missing / cells * 100, 2)
    duplicate_percent = round(duplicate_rows / max(len(frame), 1) * 100, 2)
    invalid_percent = round((invalid_values + consistency_warnings) / cells * 100, 2)
    constant_columns = [field["name"] for field in fields if field["constant"]]
    near_constant_columns = [field["name"] for field in fields if field["near_constant"]]
    quality_score = max(0, min(100, round(
        100 - min(40, missing_percent * 1.2)
        - min(25, duplicate_percent * 0.5)
        - min(25, invalid_percent * 2)
        - len(constant_columns) / max(len(fields), 1) * 10
    )))

    quality_issues = []
    if missing:
        quality_issues.append({"severity": "warning", "message": f"{missing:,} missing or blank cell(s) ({missing_percent}%)."})
    if duplicate_rows:
        quality_issues.append({"severity": "warning", "message": f"{duplicate_rows:,} duplicate row(s) ({duplicate_percent}%)."})
    if invalid_values or consistency_warnings:
        quality_issues.append({"severity": "warning", "message": f"{invalid_values:,} invalid value(s) and {consistency_warnings:,} consistency warning(s) detected."})
    if constant_columns:
        quality_issues.append({"severity": "warning", "message": f"Constant columns: {', '.join(constant_columns[:8])}."})
    if near_constant_columns:
        quality_issues.append({"severity": "info", "message": f"Near-constant columns (at least 98% one value): {', '.join(near_constant_columns[:8])}."})

    visualizations = visualization_summary(frame, frame, numeric_limit=12, categorical_limit=8)
    visualizations.update({
        "missingness": [
            {"column": field["name"], "percent": field["missing_percent"]}
            for field in sorted(fields, key=lambda item: item["missing_percent"], reverse=True)[:12]
        ],
        "dates": _date_charts(fields, frame),
        "correlation": _correlation_chart(fields, frame),
    })
    type_counts = {
        kind: sum(field["semantic_type"] == kind for field in fields)
        for kind in ("numerical", "categorical", "datetime")
    }
    return {
        "version_id": version_id,
        "rows": int(len(frame)),
        "columns": int(len(frame.columns)),
        "file_size_bytes": int(artifact_path.stat().st_size),
        "memory_size_bytes": int(frame.memory_usage(index=True, deep=True).sum()),
        "missing_cells": missing,
        "missing_percent": missing_percent,
        "duplicate_rows": duplicate_rows,
        "duplicate_percent": duplicate_percent,
        "invalid_values": invalid_values,
        "consistency_warnings": consistency_warnings,
        "quality_score": quality_score,
        "quality_issues": quality_issues,
        "constant_columns": constant_columns,
        "near_constant_columns": near_constant_columns,
        "type_counts": type_counts,
        "fields": fields,
        "visualizations": visualizations,
    }
