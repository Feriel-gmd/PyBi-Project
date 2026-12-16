"""Shared row filters and KPI calculations for EDA, reports, and exports."""

from __future__ import annotations

from math import isfinite
from typing import Any

import pandas as pd

from app.services.schema_utils import infer_semantic_type


def _parse_datetime(value: Any, label: str) -> pd.Timestamp | None:
    if value in (None, ""):
        return None
    try:
        parsed = pd.to_datetime(value, errors="raise", utc=True)
        if label == "end" and isinstance(value, str) and len(value.strip()) == 10:
            parsed += pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
        return parsed
    except (TypeError, ValueError) as error:
        raise ValueError(f"'{value}' is not a valid {label} date/time.") from error


def apply_filters(frame: pd.DataFrame, filters: list[dict[str, Any]] | None) -> tuple[pd.DataFrame, list[str]]:
    """Apply validated categorical, numeric, and date filters in sequence."""
    result = frame.copy()
    warnings: list[str] = []
    for rule in filters or []:
        column = str(rule.get("column", ""))
        kind = str(rule.get("kind", "")).lower()
        if column not in result.columns:
            raise ValueError(f"Filter column '{column}' is unavailable in this dataset version.")

        semantic_type = infer_semantic_type(result[column])
        if kind == "categorical":
            if semantic_type != "categorical":
                raise ValueError(f"Categorical filters require a categorical field; '{column}' is {semantic_type}.")
            values = rule.get("values", [])
            if not isinstance(values, list):
                raise ValueError(f"Choose one or more values for '{column}'.")
            if values:
                labels = result[column].astype("string").fillna("(Missing)")
                result = result.loc[labels.isin([str(value) for value in values])].copy()
        elif kind == "numerical":
            if semantic_type != "numerical":
                raise ValueError(f"Numeric ranges require a numerical field; '{column}' is {semantic_type}.")
            minimum = rule.get("min")
            maximum = rule.get("max")
            try:
                low = None if minimum in (None, "") else float(minimum)
                high = None if maximum in (None, "") else float(maximum)
            except (TypeError, ValueError) as error:
                raise ValueError(f"Enter valid numeric bounds for '{column}'.") from error
            if (low is not None and not isfinite(low)) or (high is not None and not isfinite(high)):
                raise ValueError(f"Numeric bounds for '{column}' must be finite numbers.")
            if low is not None and high is not None and low > high:
                raise ValueError(f"The minimum for '{column}' cannot exceed its maximum.")
            if low is None and high is None:
                continue
            values = pd.to_numeric(result[column], errors="coerce")
            invalid = int((result[column].notna() & values.isna()).sum())
            if invalid:
                warnings.append(f"Excluded {invalid} invalid numeric value(s) while filtering '{column}'.")
            mask = values.notna()
            if low is not None:
                mask &= values >= low
            if high is not None:
                mask &= values <= high
            result = result.loc[mask].copy()
        elif kind == "datetime":
            if semantic_type != "datetime":
                raise ValueError(f"Date ranges require a date/time field; '{column}' is {semantic_type}.")
            start = _parse_datetime(rule.get("start"), "start")
            end = _parse_datetime(rule.get("end"), "end")
            if start is not None and end is not None and start > end:
                raise ValueError(f"The start date for '{column}' cannot be after its end date.")
            if start is None and end is None:
                continue
            values = pd.to_datetime(result[column], errors="coerce", format="mixed", utc=True)
            invalid = int((result[column].notna() & values.isna()).sum())
            if invalid:
                warnings.append(f"Excluded {invalid} invalid date/time value(s) while filtering '{column}'.")
            mask = values.notna()
            if start is not None:
                mask &= values >= start
            if end is not None:
                mask &= values <= end
            result = result.loc[mask].copy()
        else:
            raise ValueError(f"Unsupported filter type '{kind}'.")
    return result, warnings


def calculate_kpis(frame: pd.DataFrame, kpis: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Calculate configurable KPI cards from exactly the filtered row set."""
    results = []
    allowed = {"sum", "mean", "count", "min", "max", "std"}
    for definition in (kpis or [])[:8]:
        column = definition.get("column")
        aggregation = str(definition.get("aggregation", "count")).lower()
        label = str(definition.get("label") or "").strip()
        if aggregation not in allowed:
            raise ValueError(f"Unsupported KPI calculation '{aggregation}'.")
        if aggregation == "count" and not column:
            value = int(len(frame))
            resolved_label = label or "Row count"
        else:
            if column not in frame.columns:
                raise ValueError(f"KPI column '{column}' is unavailable in this dataset version.")
            if infer_semantic_type(frame[column]) != "numerical":
                raise ValueError(f"KPI '{aggregation}' requires a numerical field; '{column}' is not numerical.")
            series = pd.to_numeric(frame[column], errors="coerce").replace([float("inf"), float("-inf")], pd.NA).dropna()
            if aggregation == "count":
                value = int(series.count())
            elif series.empty:
                value = None
            else:
                operation = {
                    "sum": series.sum,
                    "mean": series.mean,
                    "min": series.min,
                    "max": series.max,
                    "std": series.std,
                }[aggregation]
                calculated = operation()
                value = round(float(calculated), 4) if pd.notna(calculated) else None
            resolved_label = label or f"{aggregation.title()} of {column}"
        results.append({"label": resolved_label, "column": column, "aggregation": aggregation, "value": value})
    return results


def records_for_json(frame: pd.DataFrame, limit: int = 50) -> list[dict[str, Any]]:
    sample = frame.head(limit).astype(object).where(pd.notna(frame.head(limit)), None).to_dict(orient="records")
    return sample
