"""Shared column semantic-type inference and schema restoration helpers."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

_DATE_HINT_RE = re.compile(r"[-/:T]|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.IGNORECASE)
_PURE_NUMBER_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


def _parse_dates(series: pd.Series) -> pd.Series:
    try:
        return pd.to_datetime(series, errors="coerce", format="mixed")
    except TypeError:
        return pd.to_datetime(series, errors="coerce")


def infer_semantic_type(series: pd.Series) -> str:
    """Classify a Series as 'numerical', 'datetime', or 'categorical'."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_bool_dtype(series):
        return "categorical"
    if pd.api.types.is_numeric_dtype(series):
        return "numerical"
    if isinstance(series.dtype, pd.CategoricalDtype):
        return "categorical"

    non_null = series.dropna().astype(str).str.strip()
    non_null = non_null[non_null != ""]
    if non_null.empty:
        return "categorical"

    sample = non_null.head(200)
    # Require date/time punctuation or month names so plain numeric codes are not misclassified as dates.
    hinted = sample[sample.str.contains(_DATE_HINT_RE, regex=True) & ~sample.str.match(_PURE_NUMBER_RE)]
    if len(hinted) < max(1, int(len(sample) * 0.7)):
        return "categorical"

    parsed = _parse_dates(sample)
    # Allow a modest amount of invalid date data while still requiring a clear majority.
    if parsed.notna().mean() >= 0.65:
        return "datetime"
    return "categorical"


def build_schema(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Build column metadata including pandas dtype, semantic type, and missing count."""
    return [
        {
            "name": str(col),
            "type": str(frame[col].dtype),
            "semantic_type": infer_semantic_type(frame[col]),
            "missing": int(frame[col].isna().sum()),
        }
        for col in frame.columns
    ]


def apply_schema_types(frame: pd.DataFrame, schema: list[dict[str, Any]]) -> pd.DataFrame:
    """Restore explicit pandas dtypes from stored version metadata after CSV reload."""
    if not schema:
        return frame
    result = frame.copy()
    for field in schema:
        name = field.get("name")
        dtype_name = str(field.get("type", ""))
        if not name or name not in result.columns:
            continue
        if dtype_name.startswith("datetime64"):
            result[name] = _parse_dates(result[name])
        elif dtype_name == "category":
            result[name] = result[name].astype("category")
        elif dtype_name == "string":
            result[name] = result[name].astype("string")
        elif dtype_name == "boolean":
            truthy = {
                "true": True, "1": True, "yes": True, "y": True,
                "false": False, "0": False, "no": False, "n": False,
            }
            result[name] = (
                result[name]
                .map(lambda v: truthy.get(str(v).strip().lower()) if pd.notna(v) else pd.NA)
                .astype("boolean")
            )
        elif dtype_name == "Int64":
            result[name] = pd.to_numeric(result[name], errors="coerce").astype("Int64")
    return result
