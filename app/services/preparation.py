"""Safe pandas operations shared by preparation and transformation workflows."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

import numpy as np
import pandas as pd

PREPARATION_OPERATIONS = {
    "fill_missing", "drop_duplicates", "handle_outliers", "cast_type",
    "clean_text", "replace_values", "validate_range", "manage_columns",
    "filter_rows", "sort_rows", "select_rows",
}

TRANSFORMATION_OPERATIONS = {
    "scale", "bin", "encode", "date_extract", "derive", "text_feature",
    "derive_conditional", "group_aggregate", "melt", "pivot", "feature_select",
}

SUPPORTED_OPERATIONS = PREPARATION_OPERATIONS | TRANSFORMATION_OPERATIONS


def _require_columns(frame: pd.DataFrame, columns: list[str]) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"Unknown column(s): {', '.join(missing)}")


def _columns(params: dict[str, Any], key: str = "columns") -> list[str]:
    value = params.get(key, [])
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",") if part.strip()]
    if not isinstance(value, list):
        raise ValueError(f"{key} must be a list of column names.")
    return [str(column) for column in value]


def _numeric(frame: pd.DataFrame, column: str) -> pd.Series:
    _require_columns(frame, [column])
    values = pd.to_numeric(frame[column], errors="coerce")
    if values.notna().sum() == 0:
        raise ValueError(f"Column '{column}' has no numeric values.")
    return values


def _output_name(frame: pd.DataFrame, name: Any) -> str:
    value = str(name or "").strip()
    if not value:
        raise ValueError("Enter an output column name.")
    if value in frame.columns:
        raise ValueError(f"Column '{value}' already exists.")
    return value


def quality_report(frame: pd.DataFrame) -> dict[str, Any]:
    """Return bounded data-quality metrics without exposing filesystem details."""
    cells = max(int(frame.size), 1)
    missing_counts = {}
    fields = []
    for column in frame.columns:
        values = frame[column]
        blank = values.astype("string").str.strip().eq("").fillna(False)
        missing = int(values.isna().sum() + blank.sum())
        missing_counts[str(column)] = missing
        fields.append({
            "name": str(column),
            "type": str(values.dtype),
            "missing": missing,
            "missing_percent": round(missing / max(len(frame), 1) * 100, 2),
            "unique": int(values.nunique(dropna=True)),
        })
    return {
        "rows": int(len(frame)),
        "columns": int(len(frame.columns)),
        "missing_cells": sum(missing_counts.values()),
        "missing_percent": round(sum(missing_counts.values()) / cells * 100, 2),
        "duplicate_rows": int(frame.duplicated().sum()) if len(frame.columns) else 0,
        "fields": fields,
    }


def _fill_missing(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    strategy = str(params.get("strategy", "median"))
    if strategy == "drop_rows" and not column:
        normalized = frame.replace(r"^\s*$", np.nan, regex=True)
        return normalized.dropna().copy(), {"strategy": strategy, "scope": "all columns"}
    if strategy == "drop_columns" and not column:
        threshold = float(params.get("threshold", 50))
        if not 0 <= threshold <= 100:
            raise ValueError("Missingness threshold must be between 0 and 100 percent.")
        normalized = frame.replace(r"^\s*$", np.nan, regex=True)
        missing_percent = normalized.isna().mean() * 100
        dropped = [str(name) for name in missing_percent[missing_percent > threshold].index]
        result = frame.drop(columns=dropped)
        if not len(result.columns):
            raise ValueError("The threshold would remove every dataset column.")
        return result.copy(), {"strategy": strategy, "threshold": threshold, "dropped_columns": dropped}
    _require_columns(frame, [column])
    series = frame[column].copy()
    if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
        series = series.replace(r"^\s*$", pd.NA, regex=True)
    fitted: dict[str, Any] = {"strategy": strategy, "column": column}

    if strategy == "drop_rows":
        result = frame.loc[series.notna()].copy()
    elif strategy == "drop_columns":
        threshold = float(params.get("threshold", 50))
        if not 0 <= threshold <= 100:
            raise ValueError("Missingness threshold must be between 0 and 100 percent.")
        percent_missing = float(series.isna().mean() * 100)
        result = frame.drop(columns=[column]) if percent_missing > threshold else frame.copy()
        fitted["missing_percent"] = round(percent_missing, 3)
    elif strategy == "constant":
        result = frame.copy()
        result[column] = series.fillna(params.get("value", ""))
    elif strategy in {"mean", "median", "mode", "group_mean", "group_median", "group_mode"}:
        if strategy.startswith("group_"):
            group_column = str(params.get("group_column", ""))
            _require_columns(frame, [group_column])
            method = strategy.removeprefix("group_")
            grouped = series.groupby(frame[group_column], dropna=False)
            if method == "mode":
                fill_values = grouped.agg(
                    lambda values: values.mode().iloc[0] if not values.mode().empty else np.nan
                ).to_dict()
            else:
                fill_values = getattr(grouped, method)().to_dict()
            replacement = frame[group_column].map(fill_values)
            global_fill = getattr(series, method)()
            result = frame.copy()
            result[column] = series.fillna(replacement).fillna(global_fill)
            fitted.update({"group_column": group_column, "fallback": _json_value(global_fill)})
        else:
            if strategy in {"mean", "median"} and not pd.api.types.is_numeric_dtype(series):
                raise ValueError(f"{strategy.title()} imputation requires a numeric column.")
            fill_value = series.mode().iloc[0] if strategy == "mode" and not series.mode().empty else getattr(series, strategy)()
            if pd.isna(fill_value):
                raise ValueError(f"No usable {strategy} value exists for '{column}'.")
            result = frame.copy()
            result[column] = series.fillna(fill_value)
            fitted["value"] = _json_value(fill_value)
    elif strategy in {"ffill", "bfill"}:
        result = frame.copy()
        result[column] = getattr(series, strategy)()
    elif strategy == "interpolate":
        if not pd.api.types.is_numeric_dtype(series):
            raise ValueError("Interpolation requires a numeric column.")
        result = frame.copy()
        result[column] = series.interpolate(method="linear", limit_direction="both")
    elif strategy == "indicator":
        indicator = _output_name(frame, params.get("output", f"{column}_was_missing"))
        result = frame.copy()
        result[indicator] = series.isna()
        fitted["output"] = indicator
    else:
        raise ValueError("Choose a supported missing-value strategy.")
    return result, fitted


def _drop_duplicates(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    columns = _columns(params)
    if columns:
        _require_columns(frame, columns)
    keep = params.get("keep", "first")
    if keep not in {"first", "last", "none"}:
        raise ValueError("Duplicate retention must be first, last, or none.")
    before = len(frame)
    result = frame.drop_duplicates(subset=columns or None, keep=False if keep == "none" else keep)
    return result, {"removed_rows": before - len(result), "columns": columns, "keep": keep}


def _handle_outliers(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    values = _numeric(frame, column)
    method = str(params.get("method", "iqr"))
    valid = values.dropna()
    if method == "iqr":
        q1, q3 = valid.quantile([0.25, 0.75])
        spread = q3 - q1
        lower = float(params.get("lower", q1 - 1.5 * spread))
        upper = float(params.get("upper", q3 + 1.5 * spread))
    elif method == "zscore":
        center = valid.mean()
        spread = valid.std(ddof=0)
        cutoff = float(params.get("cutoff", 3))
        lower, upper = float(center - cutoff * spread), float(center + cutoff * spread)
    elif method == "modified_zscore":
        center = valid.median()
        mad = (valid - center).abs().median()
        cutoff = float(params.get("cutoff", 3.5))
        spread = mad * 1.4826
        lower, upper = float(center - cutoff * spread), float(center + cutoff * spread)
    elif method == "percentile":
        low_q = float(params.get("lower_percentile", 1)) / 100
        high_q = float(params.get("upper_percentile", 99)) / 100
        if not 0 <= low_q < high_q <= 1:
            raise ValueError("Percentiles must be ordered between 0 and 100.")
        lower, upper = (float(x) for x in valid.quantile([low_q, high_q]))
    else:
        raise ValueError("Choose IQR, Z-score, modified Z-score, or percentile detection.")
    if lower > upper:
        raise ValueError("The lower outlier boundary must not exceed the upper boundary.")

    mask = values.lt(lower) | values.gt(upper)
    action = str(params.get("action", "flag"))
    result = frame.copy()
    if action == "remove":
        result = result.loc[~mask.fillna(False)].copy()
    elif action == "cap":
        result[column] = values.clip(lower, upper)
    elif action == "flag":
        flag_name = _output_name(frame, params.get("output", f"{column}_is_outlier"))
        result[flag_name] = mask.fillna(False)
    else:
        raise ValueError("Choose flag, cap, or remove for outliers.")
    return result, {"column": column, "method": method, "action": action,
                    "lower_bound": lower, "upper_bound": upper,
                    "outlier_rows": int(mask.sum())}


def _cast_type(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    _require_columns(frame, [column])
    target = str(params.get("target", "float"))
    errors = str(params.get("errors", "coerce"))
    if errors not in {"coerce", "raise"}:
        raise ValueError("Conversion errors must be coerced or rejected.")
    series = frame[column]
    try:
        if target in {"integer", "float"}:
            converted = pd.to_numeric(series, errors=errors)
            converted = converted.astype("Int64") if target == "integer" and errors == "coerce" else converted.astype("int64" if target == "integer" else "float64")
        elif target == "datetime":
            converted = pd.to_datetime(series, errors=errors)
        elif target == "category":
            converted = series.astype("category")
        elif target == "string":
            converted = series.astype("string")
        elif target == "boolean":
            truthy = {"true": True, "1": True, "yes": True, "y": True, "false": False, "0": False, "no": False, "n": False}
            converted = series.map(lambda value: truthy.get(str(value).strip().lower()) if pd.notna(value) else pd.NA).astype("boolean")
            if errors == "raise" and converted.isna().sum() > series.isna().sum():
                raise ValueError("Some values are not recognizable as true or false.")
        else:
            raise ValueError("Choose integer, float, datetime, category, string, or boolean.")
    except (TypeError, ValueError) as error:
        raise ValueError(f"Could not convert '{column}' to {target}: {error}") from error
    result = frame.copy()
    result[column] = converted
    return result, {"column": column, "target": target, "errors": errors,
                    "invalid_values": int(converted.isna().sum() - series.isna().sum())}


def _clean_text(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    _require_columns(frame, [column])
    series = frame[column].astype("string")
    if params.get("trim", True):
        series = series.str.strip()
    if params.get("collapse_spaces", True):
        series = series.str.replace(r"\s+", " ", regex=True)
    case = str(params.get("case", "preserve"))
    if case not in {"preserve", "lower", "upper", "title"}:
        raise ValueError("Choose preserve, lower, upper, or title case.")
    if case != "preserve":
        series = getattr(series.str, case)()
    if params.get("remove_punctuation"):
        series = series.map(
            lambda value: "".join(
                character for character in value
                if not unicodedata.category(character).startswith(("P", "S"))
            ) if pd.notna(value) else value
        )
    normalization = str(params.get("unicode_normalization", "NFC"))
    if normalization not in {"NFC", "NFKC", "NFD", "NFKD"}:
        raise ValueError("Choose a supported Unicode normalization form.")
    series = series.map(lambda value: unicodedata.normalize(normalization, value) if pd.notna(value) else value)
    if params.get("remove_accents"):
        series = series.map(lambda value: "".join(char for char in unicodedata.normalize("NFKD", value) if not unicodedata.combining(char)) if pd.notna(value) else value)
    remove_pattern = str(params.get("remove_pattern", ""))
    if remove_pattern:
        if len(remove_pattern) > 128:
            raise ValueError("The removal pattern must be 128 characters or fewer.")
        try:
            re.compile(remove_pattern)
        except re.error as error:
            raise ValueError(f"Invalid removal pattern: {error}") from error
        series = series.str.replace(remove_pattern, "", regex=True)
    standardized = bool(params.get("standardize_categories"))
    if standardized:
        normalized = series.str.strip().str.replace(r"\s+", " ", regex=True).str.casefold()
        canonical = {}
        for key, group in series.groupby(normalized, dropna=True):
            canonical[key] = group.value_counts().index[0]
        series = normalized.map(canonical).where(normalized.notna(), series)
    result = frame.copy()
    result[column] = series
    return result, {"column": column, "case": case, "unicode_normalization": normalization,
                    "remove_accents": bool(params.get("remove_accents")), "remove_pattern": remove_pattern,
                    "standardize_categories": standardized}


def _replace_values(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    _require_columns(frame, [column])
    mapping = params.get("mapping")
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError("Provide a non-empty value mapping.")
    result = frame.copy()
    result[column] = result[column].replace(mapping)
    return result, {"column": column, "mapping_count": len(mapping)}


def _validate_range(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    values = _numeric(frame, column)
    lower = params.get("minimum")
    upper = params.get("maximum")
    lower = float(lower) if lower not in (None, "") else None
    upper = float(upper) if upper not in (None, "") else None
    if lower is None and upper is None:
        raise ValueError("Enter at least one numerical boundary.")
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("Minimum must not exceed maximum.")
    invalid = (values.lt(lower) if lower is not None else False) | (values.gt(upper) if upper is not None else False)
    action = str(params.get("action", "flag"))
    result = frame.copy()
    if action == "flag":
        output = _output_name(frame, params.get("output", f"{column}_is_invalid"))
        result[output] = invalid.fillna(False)
    elif action == "clip":
        result[column] = values.clip(lower=lower, upper=upper)
    elif action == "missing":
        result.loc[invalid.fillna(False), column] = np.nan
    else:
        raise ValueError("Choose flag, clip, or replace invalid values with missing.")
    return result, {"column": column, "minimum": lower, "maximum": upper,
                    "action": action, "invalid_rows": int(invalid.sum())}


def _manage_columns(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    action = str(params.get("action", "drop"))
    columns = _columns(params)
    result = frame.copy()
    if action == "rename":
        old, new = str(params.get("from", "")), str(params.get("to", "")).strip()
        _require_columns(frame, [old])
        if not new or (new in frame.columns and new != old):
            raise ValueError("Enter a unique new column name.")
        result = result.rename(columns={old: new})
    elif action == "drop":
        _require_columns(frame, columns)
        result = result.drop(columns=columns)
    elif action == "keep":
        _require_columns(frame, columns)
        if not columns:
            raise ValueError("Select at least one column to keep.")
        result = result[columns].copy()
    elif action == "reorder":
        _require_columns(frame, columns)
        if set(columns) != set(frame.columns) or len(columns) != len(frame.columns):
            raise ValueError("Reorder must include each column exactly once.")
        result = result[columns].copy()
    else:
        raise ValueError("Choose rename, drop, keep, or reorder columns.")
    if len(result.columns) == 0:
        raise ValueError("An operation cannot remove every dataset column.")
    return result, {"action": action, "columns": columns}


def _filter_rows(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    _require_columns(frame, [column])
    series = frame[column]
    operator = str(params.get("operator", "equals"))
    value = params.get("value")
    if operator == "equals":
        compare_value = value
        if pd.api.types.is_numeric_dtype(series) and value not in (None, ""):
            compare_value = float(value)
        elif pd.api.types.is_datetime64_any_dtype(series) and value not in (None, ""):
            compare_value = pd.to_datetime(value)
        mask = series.eq(compare_value)
    elif operator == "not_equals":
        compare_value = float(value) if pd.api.types.is_numeric_dtype(series) and value not in (None, "") else value
        mask = series.ne(compare_value)
    elif operator in {"greater", "greater_equal", "less", "less_equal"}:
        numeric = pd.to_numeric(series, errors="coerce")
        threshold = float(value)
        mask = {"greater": numeric.gt, "greater_equal": numeric.ge,
                "less": numeric.lt, "less_equal": numeric.le}[operator](threshold)
    elif operator == "contains":
        mask = series.astype("string").str.contains(str(value), case=False, regex=False, na=False)
    elif operator == "starts_with":
        mask = series.astype("string").str.startswith(str(value), na=False)
    elif operator == "ends_with":
        mask = series.astype("string").str.endswith(str(value), na=False)
    elif operator == "is_missing":
        mask = series.isna()
    elif operator == "not_missing":
        mask = series.notna()
    elif operator == "in":
        choices = value if isinstance(value, list) else [part.strip() for part in str(value).split(",")]
        mask = series.isin(choices)
    else:
        raise ValueError("Choose a supported row filter condition.")
    filtered = frame.loc[mask.fillna(False)].copy()
    return filtered, {"column": column, "operator": operator, "kept_rows": len(filtered)}


def _sort_rows(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    columns = _columns(params)
    if not columns:
        raise ValueError("Select at least one column to sort by.")
    _require_columns(frame, columns)
    direction = str(params.get("direction", "ascending"))
    if direction not in {"ascending", "descending"}:
        raise ValueError("Choose ascending or descending sort order.")
    return frame.sort_values(columns, ascending=direction == "ascending", kind="mergesort"), {
        "columns": columns, "direction": direction,
    }


def _select_rows(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    start = int(params.get("start", 0))
    end = int(params.get("end", len(frame)))
    if start < 0 or end <= start or start >= len(frame):
        raise ValueError("Enter a valid zero-based row range; end is exclusive.")
    return frame.iloc[start:min(end, len(frame))].copy(), {"start": start, "end": min(end, len(frame))}


def _scale(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    columns = _columns(params)
    if not columns:
        raise ValueError("Select one or more numeric columns to scale.")
    _require_columns(frame, columns)
    numeric = frame[columns].apply(pd.to_numeric, errors="coerce")
    if numeric.isna().any().any():
        raise ValueError("Scaling requires complete numeric values in the selected columns.")
    method = str(params.get("method", "standard"))
    result = frame.copy()
    fitted: dict[str, Any] = {"method": method, "columns": columns, "parameters": {}}
    if method == "minmax":
        low = float(params.get("range_min", 0))
        high = float(params.get("range_max", 1))
        if low >= high:
            raise ValueError("The minimum scaling value must be less than the maximum.")
        minimum, span = numeric.min(), numeric.max() - numeric.min()
        scaled = (numeric - minimum).div(span.replace(0, np.nan)).fillna(0) * (high - low) + low
        fitted["parameters"] = {column: {"minimum": float(minimum[column]), "span": float(span[column])} for column in columns}
    elif method in {"standard", "robust"}:
        center = numeric.mean() if method == "standard" else numeric.median()
        spread = numeric.std(ddof=0) if method == "standard" else numeric.quantile(0.75) - numeric.quantile(0.25)
        scaled = numeric.sub(center).div(spread.replace(0, np.nan)).fillna(0)
        fitted["parameters"] = {column: {"center": float(center[column]), "scale": float(spread[column])} for column in columns}
    elif method == "log":
        if (numeric <= 0).any().any():
            raise ValueError("Natural log scaling requires values greater than zero.")
        scaled = np.log(numeric)
    elif method == "sqrt":
        if (numeric < 0).any().any():
            raise ValueError("Square-root scaling requires non-negative values.")
        scaled = np.sqrt(numeric)
    elif method == "power":
        from sklearn.preprocessing import PowerTransformer

        transformer = PowerTransformer(method="yeo-johnson", standardize=False)
        scaled = pd.DataFrame(transformer.fit_transform(numeric), columns=columns, index=numeric.index)
        fitted["parameters"] = {"method": "yeo-johnson", "lambdas": transformer.lambdas_.tolist()}
    elif method == "normalize":
        from sklearn.preprocessing import normalize

        scaled = pd.DataFrame(normalize(numeric, norm="l2"), columns=columns, index=numeric.index)
    else:
        raise ValueError("Choose min-max, standard, robust, log, square-root, power, or normalize scaling.")
    result[columns] = scaled
    return result, fitted


def _bin(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    output = _output_name(frame, params.get("output", f"{column}_band"))
    values = _numeric(frame, column)
    bins = int(params.get("bins", 5))
    if not 2 <= bins <= 100:
        raise ValueError("Choose between 2 and 100 bins.")
    method = str(params.get("method", "equal_width"))
    if method == "equal_width":
        result_values = pd.cut(values, bins=bins, labels=params.get("labels"), duplicates="drop")
    elif method == "quantile":
        result_values = pd.qcut(values, q=bins, labels=params.get("labels"), duplicates="drop")
    else:
        raise ValueError("Choose equal-width or quantile binning.")
    result = frame.copy()
    result[output] = result_values
    return result, {"column": column, "output": output, "method": method, "bins": bins}


def _encode(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    _require_columns(frame, [column])
    method = str(params.get("method", "one_hot"))
    result = frame.copy()
    values = frame[column].astype("string")
    fitted: dict[str, Any] = {"column": column, "method": method}
    if method == "one_hot":
        encoded = pd.get_dummies(values, prefix=column, prefix_sep="_", dummy_na=bool(params.get("include_missing", False)), dtype="int64")
        if params.get("drop_first") and len(encoded.columns) > 1:
            encoded = encoded.iloc[:, 1:]
        result = pd.concat([result.drop(columns=[column]), encoded], axis=1)
        fitted["columns"] = [str(name) for name in encoded.columns]
    elif method in {"label", "ordinal", "binary", "frequency"}:
        unique = values.dropna().unique().tolist()
        order = params.get("order")
        if method == "ordinal":
            if not isinstance(order, list) or not order:
                raise ValueError("Ordinal encoding needs an ordered list of category values.")
            unique = [str(value) for value in order]
            unknown = set(values.dropna().unique()) - set(unique)
            if unknown:
                raise ValueError("The ordinal order must include every observed category.")
        if method in {"label", "ordinal", "binary"}:
            codes = {value: index for index, value in enumerate(unique)}
            mapped = values.map(codes)
            if method == "label" or method == "ordinal":
                result[column] = mapped.astype("Int64")
                fitted["categories"] = unique
            else:
                width = max(1, int(np.ceil(np.log2(max(len(unique), 2)))))
                result = result.drop(columns=[column])
                output_columns = []
                for bit in range(width):
                    output = f"{column}_bit_{bit + 1}"
                    _output_name(result, output)
                    result[output] = mapped.map(lambda value: ((int(value) >> bit) & 1) if pd.notna(value) else 0).astype("int64")
                    output_columns.append(output)
                fitted.update({"categories": unique, "columns": output_columns})
        else:
            frequencies = values.value_counts(normalize=True, dropna=False).to_dict()
            result[column] = values.map(frequencies).astype("float64")
            fitted["frequencies"] = {str(key): float(value) for key, value in frequencies.items()}
    else:
        raise ValueError("Choose one-hot, label, ordinal, binary, or frequency encoding.")
    return result, fitted


def _date_extract(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    _require_columns(frame, [column])
    parts = _columns(params, "parts")
    supported = {"year", "month", "day", "hour", "weekday", "quarter", "week", "dayofyear", "age"}
    if not parts or set(parts) - supported:
        raise ValueError("Select supported date components: year, month, day, hour, weekday, quarter, week, dayofyear, age.")
    dates = pd.to_datetime(frame[column], errors="coerce")
    result = frame.copy()
    accessors = {"year": dates.dt.year, "month": dates.dt.month, "day": dates.dt.day,
                 "hour": dates.dt.hour, "weekday": dates.dt.dayofweek,
                 "quarter": dates.dt.quarter, "week": dates.dt.isocalendar().week.astype("float64"),
                 "dayofyear": dates.dt.dayofyear}
    for part in parts:
        output = _output_name(result, params.get("output") if len(parts) == 1 and params.get("output") else f"{column}_{part}")
        if part == "age":
            reference = pd.Timestamp(params.get("reference_date") or pd.Timestamp.today().date())
            result[output] = ((reference - dates).dt.days / 365.2425).astype("Int64")
        else:
            result[output] = accessors[part]
    return result, {"column": column, "parts": parts}


def _derive(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    left, operation = str(params.get("left", "")), str(params.get("operation", "subtract"))
    _require_columns(frame, [left])
    output = _output_name(frame, params.get("output"))
    first = pd.to_numeric(frame[left], errors="coerce")
    right_column = str(params.get("right", ""))
    if right_column:
        _require_columns(frame, [right_column])
        second = pd.to_numeric(frame[right_column], errors="coerce")
    else:
        second = float(params.get("constant", 0))
    operators = {
        "add": lambda a, b: a + b,
        "subtract": lambda a, b: a - b,
        "multiply": lambda a, b: a * b,
        "divide": lambda a, b: a / b.replace(0, np.nan) if isinstance(b, pd.Series) else (a / b if b else np.nan),
    }
    if operation not in operators:
        raise ValueError("Choose add, subtract, multiply, or divide.")
    result = frame.copy()
    result[output] = operators[operation](first, second)
    return result, {"left": left, "right": right_column or None, "operation": operation, "output": output}


def _derive_conditional(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column = str(params.get("column", ""))
    _require_columns(frame, [column])
    operator = str(params.get("operator", "equals"))
    expected = params.get("condition_value", "")
    series = frame[column]
    if operator == "equals":
        expected_value = float(expected) if pd.api.types.is_numeric_dtype(series.dtype) else expected
        mask = series.eq(expected_value)
    elif operator == "not_equals":
        expected_value = float(expected) if pd.api.types.is_numeric_dtype(series.dtype) else expected
        mask = series.ne(expected_value)
    elif operator == "greater": mask = pd.to_numeric(series, errors="coerce").gt(float(expected))
    elif operator == "greater_equal": mask = pd.to_numeric(series, errors="coerce").ge(float(expected))
    elif operator == "less": mask = pd.to_numeric(series, errors="coerce").lt(float(expected))
    elif operator == "less_equal": mask = pd.to_numeric(series, errors="coerce").le(float(expected))
    elif operator == "contains": mask = series.astype("string").str.contains(str(expected), case=False, regex=False, na=False)
    elif operator == "is_missing": mask = series.isna()
    elif operator == "not_missing": mask = series.notna()
    else: raise ValueError("Choose a supported conditional feature rule.")
    output = _output_name(frame, params.get("output"))
    result = frame.copy()
    result[output] = np.where(mask.fillna(False), params.get("true_value", 1), params.get("false_value", 0))
    return result, {"column": column, "operator": operator, "condition_value": expected,
                    "true_value": params.get("true_value", 1), "false_value": params.get("false_value", 0),
                    "output": output, "matching_rows": int(mask.fillna(False).sum())}


def _text_feature(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    column, feature = str(params.get("column", "")), str(params.get("feature", "length"))
    _require_columns(frame, [column])
    output = _output_name(frame, params.get("output", f"{column}_{feature}"))
    values = frame[column].astype("string")
    if feature == "length":
        derived = values.str.len()
    elif feature == "word_count":
        derived = values.str.split().str.len()
    elif feature == "split_part":
        separator = str(params.get("separator", ","))
        part = int(params.get("part", 0))
        derived = values.str.split(separator, regex=False).str.get(part)
    elif feature == "replace":
        old, new = str(params.get("find", "")), str(params.get("replace", ""))
        if not old:
            raise ValueError("Enter text to find.")
        derived = values.str.replace(old, new, regex=False)
    elif feature == "regex_extract":
        pattern = str(params.get("pattern", ""))
        if not pattern or len(pattern) > 128:
            raise ValueError("Enter a regular expression up to 128 characters.")
        try:
            re.compile(pattern)
            derived = values.str.extract(f"({pattern})", expand=False)
        except re.error as error:
            raise ValueError("The regular expression is invalid.") from error
    else:
        raise ValueError("Choose length, word count, split part, replace, or regex extract.")
    result = frame.copy()
    result[output] = derived
    return result, {"column": column, "feature": feature, "output": output}


def _group_aggregate(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    group_by = _columns(params, "group_by")
    column = str(params.get("column", ""))
    aggregations = _columns(params, "aggregations")
    allowed = {"sum", "mean", "median", "min", "max", "count", "std"}
    _require_columns(frame, group_by + ([column] if column else []))
    if not group_by or not aggregations or set(aggregations) - allowed:
        raise ValueError("Choose grouping columns and supported aggregations.")
    target = column or group_by[0]
    grouped = frame.groupby(group_by, dropna=False)[target].agg(aggregations).reset_index()
    if isinstance(grouped.columns, pd.MultiIndex):
        grouped.columns = ["_".join(str(value) for value in column_tuple if value != "") for column_tuple in grouped.columns]
    else:
        grouped.columns = [str(value) for value in grouped.columns]
    return grouped, {"group_by": group_by, "column": target, "aggregations": aggregations}


def _melt(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    id_vars, value_vars = _columns(params, "id_vars"), _columns(params, "value_vars")
    _require_columns(frame, id_vars + value_vars)
    if not value_vars:
        raise ValueError("Select one or more value columns to reshape.")
    variable_name = str(params.get("variable_name", "variable"))
    value_name = str(params.get("value_name", "value"))
    if variable_name == value_name or variable_name in id_vars or value_name in id_vars:
        raise ValueError("Choose unique variable and value output names.")
    result = frame.melt(id_vars=id_vars, value_vars=value_vars, var_name=variable_name, value_name=value_name)
    return result, {"id_vars": id_vars, "value_vars": value_vars,
                    "variable_name": variable_name, "value_name": value_name}


def _pivot(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    index = _columns(params, "index")
    pivot_column, value_column = str(params.get("columns", "")), str(params.get("values", ""))
    _require_columns(frame, index + [pivot_column, value_column])
    if frame[pivot_column].nunique(dropna=True) > 200:
        raise ValueError("Pivot column has too many values (maximum 200).")
    aggregation = str(params.get("aggregation", "mean"))
    if aggregation not in {"sum", "mean", "median", "min", "max", "count", "first"}:
        raise ValueError("Choose a supported pivot aggregation.")
    result = frame.pivot_table(index=index, columns=pivot_column, values=value_column,
                               aggfunc=aggregation, dropna=False).reset_index()
    result.columns = ["_".join(str(item) for item in name if str(item)) if isinstance(name, tuple) else str(name) for name in result.columns]
    return result, {"index": index, "columns": pivot_column, "values": value_column, "aggregation": aggregation}


def _feature_select(frame: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    method = str(params.get("method", "constant"))
    threshold = float(params.get("threshold", 0.95))
    if method == "constant":
        dropped = [column for column in frame.columns if frame[column].nunique(dropna=False) <= 1]
    elif method == "low_variance":
        limit = float(params.get("variance_threshold", 0.0))
        numeric = frame.select_dtypes(include=["number"])
        dropped = [column for column in numeric.columns if float(numeric[column].var(ddof=0)) <= limit]
    elif method == "high_correlation":
        if not 0 <= threshold <= 1:
            raise ValueError("Correlation threshold must be between 0 and 1.")
        numeric = frame.select_dtypes(include=["number"])
        correlation = numeric.corr().abs()
        upper = correlation.where(np.triu(np.ones(correlation.shape), k=1).astype(bool))
        dropped = [column for column in upper.columns if (upper[column] > threshold).any()]
    else:
        raise ValueError("Choose constant, low variance, or high correlation selection.")
    if len(dropped) == len(frame.columns):
        raise ValueError("Feature selection would remove every column.")
    return frame.drop(columns=dropped), {"method": method, "dropped_columns": [str(column) for column in dropped]}


def _json_value(value: Any) -> Any:
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


_OPERATIONS = {
    "fill_missing": _fill_missing,
    "drop_duplicates": _drop_duplicates,
    "handle_outliers": _handle_outliers,
    "cast_type": _cast_type,
    "clean_text": _clean_text,
    "replace_values": _replace_values,
    "validate_range": _validate_range,
    "manage_columns": _manage_columns,
    "filter_rows": _filter_rows,
    "sort_rows": _sort_rows,
    "select_rows": _select_rows,
    "scale": _scale,
    "bin": _bin,
    "encode": _encode,
    "date_extract": _date_extract,
    "derive": _derive,
    "derive_conditional": _derive_conditional,
    "text_feature": _text_feature,
    "group_aggregate": _group_aggregate,
    "melt": _melt,
    "pivot": _pivot,
    "feature_select": _feature_select,
}


def apply_pipeline(frame: pd.DataFrame, operations: list[dict[str, Any]]) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Apply a validated, ordered operation list and return fitted parameters."""
    if not operations or len(operations) > 20:
        raise ValueError("A pipeline must contain between 1 and 20 operations.")
    result = frame.copy()
    applied = []
    for index, step in enumerate(operations, start=1):
        name = str(step.get("operation", ""))
        params = step.get("params", {})
        if name not in _OPERATIONS:
            raise ValueError(f"Operation {index}: unsupported operation '{name}'.")
        if not isinstance(params, dict):
            raise ValueError(f"Operation {index}: parameters must be an object.")
        before = {"rows": len(result), "columns": len(result.columns)}
        try:
            result, fitted = _OPERATIONS[name](result, params)
        except (ValueError, TypeError, KeyError, OverflowError) as error:
            raise ValueError(f"Operation {index} ({name}): {error}") from error
        applied.append({
            "operation": name,
            "params": params,
            "fitted": fitted,
            "rows_before": before["rows"],
            "rows_after": len(result),
            "columns_before": before["columns"],
            "columns_after": len(result.columns),
        })
    return result, applied


def preview_records(frame: pd.DataFrame, limit: int = 50) -> list[dict[str, Any]]:
    sample = frame.head(limit).astype(object).where(pd.notna(frame.head(limit)), None)
    return [
        {str(column): _json_value(value) for column, value in record.items()}
        for record in sample.to_dict(orient="records")
    ]


def visualization_summary(
    before: pd.DataFrame,
    after: pd.DataFrame,
    numeric_limit: int = 6,
    categorical_limit: int = 4,
) -> dict[str, list[dict[str, Any]]]:
    """Build bounded, comparable chart data from full before/after frames."""
    shared_columns = [column for column in before.columns if column in after.columns]
    numeric_columns = [
        column for column in shared_columns
        if pd.api.types.is_numeric_dtype(before[column]) or pd.api.types.is_numeric_dtype(after[column])
    ][:numeric_limit]
    categorical_columns = [
        column for column in shared_columns
        if not (pd.api.types.is_numeric_dtype(before[column]) and pd.api.types.is_numeric_dtype(after[column]))
    ][:categorical_limit]

    numeric_charts = []
    for column in numeric_columns:
        before_values = pd.to_numeric(before[column], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        after_values = pd.to_numeric(after[column], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        combined = pd.concat([before_values, after_values], ignore_index=True)
        if combined.empty:
            continue
        minimum, maximum = float(combined.min()), float(combined.max())
        if minimum == maximum:
            padding = abs(minimum) * 0.05 or 0.5
            edges = np.linspace(minimum - padding, maximum + padding, 11)
        else:
            edges = np.linspace(minimum, maximum, 11)
        before_counts, _ = np.histogram(before_values.to_numpy(), bins=edges)
        after_counts, _ = np.histogram(after_values.to_numpy(), bins=edges)
        numeric_charts.append({
            "column": str(column),
            "labels": [f"{edges[index]:.4g}–{edges[index + 1]:.4g}" for index in range(len(edges) - 1)],
            "before": before_counts.astype(int).tolist(),
            "after": after_counts.astype(int).tolist(),
        })

    categorical_charts = []
    for column in categorical_columns:
        before_values = before[column].astype("string").fillna("(Missing)")
        after_values = after[column].astype("string").fillna("(Missing)")
        combined_counts = pd.concat([before_values, after_values], ignore_index=True).value_counts().head(8)
        labels = [str(value) for value in combined_counts.index]
        categorical_charts.append({
            "column": str(column),
            "labels": labels,
            "before": [int(before_values.eq(label).sum()) for label in labels],
            "after": [int(after_values.eq(label).sum()) for label in labels],
        })

    return {"numeric": numeric_charts, "categorical": categorical_charts}
