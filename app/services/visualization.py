"""Interactive Plotly figure generation for dataset exploration and dashboards."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from app.services.schema_utils import infer_semantic_type

CHART_TYPES = {
    "bar",
    "line",
    "pie",
    "scatter",
    "histogram",
    "box",
    "heatmap",
    "donut",
    "area",
    "violin",
    "count",
    "pair",
    "table",
    "summary_table",
}

AGGREGATIONS = {"count", "sum", "mean", "median", "min", "max", "none"}

_PALETTE = [
    "#3B82F6",
    "#10B981",
    "#F59E0B",
    "#A855F7",
    "#EC4899",
    "#06B6D4",
    "#F97316",
    "#84CC16",
]
_PALETTES = {
    "precision_blue": ["#3B82F6", "#60A5FA", "#1D4ED8", "#93C5FD", "#2563EB"],
    "emerald": ["#10B981", "#34D399", "#059669", "#6EE7B7", "#047857"],
    "warm": ["#F59E0B", "#F97316", "#EF4444", "#EC4899", "#A855F7"],
    "colorful": _PALETTE,
}


def _field_types(frame: pd.DataFrame) -> dict[str, str]:
    return {str(col): infer_semantic_type(frame[col]) for col in frame.columns}


def _require_col(frame: pd.DataFrame, column: str | None, role: str) -> str:
    if not column:
        raise ValueError(f"Select a column for {role}.")
    if column not in frame.columns:
        raise ValueError(f"Column '{column}' is unavailable in this dataset version.")
    return column


def _to_numeric(series: pd.Series, column: str) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)
    if values.notna().sum() == 0:
        raise ValueError(f"Column '{column}' contains no valid numeric values.")
    return values


def _to_datetime(series: pd.Series, column: str) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(series):
        parsed = series
    else:
        try:
            parsed = pd.to_datetime(series, errors="coerce", format="mixed")
        except TypeError:
            parsed = pd.to_datetime(series, errors="coerce")
    if parsed.notna().sum() == 0:
        raise ValueError(f"Column '{column}' contains no valid date/time values.")
    return parsed


def _aggregate(
    df: pd.DataFrame,
    group_cols: list[str],
    y_col: str | None,
    agg: str,
) -> pd.DataFrame:
    if agg == "count" or not y_col:
        grouped = df.groupby(group_cols, dropna=False).size().reset_index(name="__value__")
        return grouped
    work = df.copy()
    work["__metric__"] = pd.to_numeric(work[y_col], errors="coerce").replace([np.inf, -np.inf], np.nan)
    work = work.dropna(subset=["__metric__"])
    if work.empty:
        raise ValueError(f"No valid numeric rows remain in '{y_col}' for aggregation.")
    fn_map = {
        "sum": "sum",
        "mean": "mean",
        "median": "median",
        "min": "min",
        "max": "max",
    }
    grouped = (
        work.groupby(group_cols, dropna=False)["__metric__"]
        .agg(fn_map[agg])
        .reset_index(name="__value__")
    )
    return grouped


def _apply_layout(
    fig: go.Figure,
    *,
    title: str,
    x_label: str,
    y_label: str,
    show_legend: bool,
    theme: str,
    is_pie: bool = False,
    is_table: bool = False,
) -> None:
    is_light = theme == "light"
    font_color = "#182232" if is_light else "#E2E8F0"
    muted_color = "#657287" if is_light else "#94A3B8"
    grid_color = "#E2E8F0" if is_light else "#262D3D"

    layout_kwargs: dict[str, Any] = {
        "title": {"text": title, "x": 0.02, "font": {"size": 15, "color": font_color}},
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"family": "Inter, system-ui, sans-serif", "color": font_color, "size": 12},
        "colorway": _PALETTE,
        "showlegend": show_legend,
        "legend": {"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "font": {"size": 11}},
        "margin": {"l": 58, "r": 24, "t": 58, "b": 56},
        "hovermode": "closest",
    }
    if not is_pie and not is_table:
        layout_kwargs["xaxis"] = {
            "title": {"text": x_label, "font": {"color": muted_color}},
            "gridcolor": grid_color,
            "zerolinecolor": grid_color,
            "automargin": True,
        }
        layout_kwargs["yaxis"] = {
            "title": {"text": y_label, "font": {"color": muted_color}},
            "gridcolor": grid_color,
            "zerolinecolor": grid_color,
            "automargin": True,
        }
    fig.update_layout(**layout_kwargs)


def build_chart(frame: pd.DataFrame, config: dict[str, Any]) -> dict[str, Any]:
    """Build a Plotly figure spec and metadata from a DataFrame and user config."""
    if frame.empty:
        raise ValueError("This dataset version has no rows to visualize.")

    chart_type = str(config.get("chart_type", "")).lower().strip()
    if chart_type not in CHART_TYPES:
        raise ValueError(f"Unsupported chart type '{chart_type}'.")

    agg = str(config.get("aggregation", "mean")).lower().strip()
    if agg not in AGGREGATIONS:
        raise ValueError(f"Unsupported aggregation '{agg}'.")

    types = _field_types(frame)
    x_col = config.get("x") or None
    y_col = config.get("y") or None
    color_col = config.get("color") or None
    if color_col and color_col not in frame.columns:
        raise ValueError(f"Color/group column '{color_col}' is unavailable.")
    if color_col and color_col in {x_col, y_col}:
        color_col = None

    title = str(config.get("title") or "").strip()
    x_label = str(config.get("x_label") or "").strip()
    y_label = str(config.get("y_label") or "").strip()
    show_legend = bool(config.get("show_legend", True))
    theme = str(config.get("theme", "dark")).lower()
    palette = str(config.get("palette", "precision_blue"))
    if palette not in _PALETTES:
        raise ValueError("Choose a supported chart color palette.")
    warnings: list[str] = []
    fig = go.Figure()
    rows_plotted = int(len(frame))

    if chart_type in {"bar", "count"}:
        x_col = _require_col(frame, x_col, "X-axis")
        effective_agg = "count" if chart_type == "count" or agg == "none" or not y_col else agg
        if effective_agg != "count":
            y_col = _require_col(frame, y_col, "Y-axis")
            if types[y_col] != "numerical":
                raise ValueError(
                    f"Aggregation '{effective_agg}' requires a numerical Y-axis field. '{y_col}' is {types[y_col]}."
                )

        cols = list(dict.fromkeys([x_col] + ([y_col] if y_col else []) + ([color_col] if color_col else [])))
        work = frame[cols].copy()
        work[x_col] = work[x_col].astype("string").fillna("(Missing)")
        if color_col:
            work[color_col] = work[color_col].astype("string").fillna("(Missing)")

        group_cols = [x_col] + ([color_col] if color_col else [])
        agg_df = _aggregate(work, group_cols, y_col, effective_agg)

        # Limit high-cardinality X categories to top 30 by total value for legible rendering.
        top_x = (
            agg_df.groupby(x_col)["__value__"]
            .sum()
            .sort_values(ascending=False)
            .head(30)
            .index.tolist()
        )
        if agg_df[x_col].nunique() > 30:
            warnings.append(f"Showing top 30 of {agg_df[x_col].nunique()} '{x_col}' categories.")
        agg_df = agg_df[agg_df[x_col].isin(top_x)]
        rows_plotted = int(len(work))

        if color_col:
            top_colors = agg_df[color_col].value_counts().head(10).index.tolist()
            if agg_df[color_col].nunique() > 10:
                warnings.append(f"Showing top 10 '{color_col}' groups.")
            for series_name in top_colors:
                sub = agg_df[agg_df[color_col] == series_name]
                fig.add_trace(go.Bar(x=sub[x_col].tolist(), y=sub["__value__"].tolist(), name=str(series_name)))
            fig.update_layout(barmode="group")
        else:
            agg_df = agg_df.sort_values("__value__", ascending=False)
            fig.add_trace(go.Bar(x=agg_df[x_col].tolist(), y=agg_df["__value__"].tolist(), name=y_col or "Count"))

        default_y = "Count" if effective_agg == "count" else f"{effective_agg.title()} of {y_col}"
        title = title or f"{default_y} by {x_col}"
        x_label = x_label or x_col
        y_label = y_label or default_y

    elif chart_type in {"line", "area"}:
        x_col = _require_col(frame, x_col, "X-axis")
        effective_agg = agg
        if effective_agg != "count":
            y_col = _require_col(frame, y_col, "Y-axis")
            if types[y_col] != "numerical":
                raise ValueError(
                    f"Line chart Y-axis '{y_col}' must be numerical (or use Count aggregation)."
                )

        cols = list(dict.fromkeys([x_col] + ([y_col] if y_col else []) + ([color_col] if color_col else [])))
        work = frame[cols].copy()
        if types[x_col] == "datetime":
            work[x_col] = _to_datetime(work[x_col], x_col)
            dropped = int(work[x_col].isna().sum())
            work = work.dropna(subset=[x_col])
            if dropped:
                warnings.append(f"Excluded {dropped} row(s) with missing or invalid dates.")
        elif types[x_col] == "numerical":
            work[x_col] = _to_numeric(work[x_col], x_col)
            work = work.dropna(subset=[x_col])
        else:
            work[x_col] = work[x_col].astype("string").fillna("(Missing)")

        if color_col:
            work[color_col] = work[color_col].astype("string").fillna("(Missing)")
        if work.empty:
            raise ValueError("No valid rows remain after excluding missing values.")

        if effective_agg == "none":
            plot_df = work.sort_values(x_col).copy()
            if y_col:
                plot_df["__value__"] = _to_numeric(plot_df[y_col], y_col)
                plot_df = plot_df.dropna(subset=["__value__"])
            else:
                plot_df["__value__"] = 1
        else:
            group_cols = [x_col] + ([color_col] if color_col else [])
            plot_df = _aggregate(work, group_cols, y_col, effective_agg).sort_values(x_col)

        if len(plot_df) > 3000:
            step = max(1, len(plot_df) // 3000)
            plot_df = plot_df.iloc[::step]
            warnings.append("Downsampled series to 3,000 points for responsiveness.")
        rows_plotted = int(len(plot_df))

        if color_col:
            top_colors = plot_df[color_col].value_counts().head(10).index.tolist()
            for series_name in top_colors:
                sub = plot_df[plot_df[color_col] == series_name].sort_values(x_col)
                fig.add_trace(
                    go.Scatter(
                        x=sub[x_col].tolist(),
                        y=sub["__value__"].tolist(),
                        mode="lines+markers",
                        fill="tozeroy" if chart_type == "area" else None,
                        name=str(series_name),
                    )
                )
        else:
            fig.add_trace(
                go.Scatter(
                    x=plot_df[x_col].tolist(),
                    y=plot_df["__value__"].tolist(),
                    mode="lines+markers",
                    fill="tozeroy" if chart_type == "area" else None,
                    name=y_col or "Count",
                )
            )

        default_y = (
            "Count"
            if effective_agg == "count"
            else (y_col if effective_agg == "none" else f"{effective_agg.title()} of {y_col}")
        )
        title = title or f"{default_y} over {x_col}"
        x_label = x_label or x_col
        y_label = y_label or default_y

    elif chart_type in {"pie", "donut"}:
        x_col = _require_col(frame, x_col, "category")
        effective_agg = "count" if agg == "none" or not y_col else agg
        if effective_agg != "count":
            y_col = _require_col(frame, y_col, "value")
            if types[y_col] != "numerical":
                raise ValueError(f"Pie chart values require a numerical field. '{y_col}' is {types[y_col]}.")

        cols = list(dict.fromkeys([x_col] + ([y_col] if y_col else [])))
        work = frame[cols].copy()
        work[x_col] = work[x_col].astype("string").fillna("(Missing)")
        agg_df = _aggregate(work, [x_col], y_col, effective_agg).sort_values("__value__", ascending=False)
        if (agg_df["__value__"] < 0).any():
            raise ValueError("Pie charts cannot display negative values.")
        if agg_df["__value__"].sum() == 0:
            raise ValueError("Pie chart values sum to zero.")
        if len(agg_df) > 12:
            head = agg_df.head(11)
            other_val = float(agg_df.iloc[11:]["__value__"].sum())
            agg_df = pd.concat(
                [head, pd.DataFrame({x_col: ["Other"], "__value__": [other_val]})],
                ignore_index=True,
            )
            warnings.append("Grouped smaller categories beyond the top 11 into 'Other'.")
        rows_plotted = int(len(work))
        fig.add_trace(
            go.Pie(
                labels=agg_df[x_col].tolist(),
                values=agg_df["__value__"].tolist(),
                hole=0.58 if chart_type == "donut" else 0.0,
                textinfo="label+percent",
            )
        )
        metric_name = "Count" if effective_agg == "count" else f"{effective_agg.title()} of {y_col}"
        title = title or f"{metric_name} by {x_col}"

    elif chart_type == "scatter":
        x_col = _require_col(frame, x_col, "X-axis")
        y_col = _require_col(frame, y_col, "Y-axis")
        if types[x_col] not in {"numerical", "datetime"}:
            raise ValueError(f"Scatter plot X-axis requires a numerical or date/time field. '{x_col}' is {types[x_col]}.")
        if types[y_col] != "numerical":
            raise ValueError(f"Scatter plot Y-axis requires a numerical field. '{y_col}' is {types[y_col]}.")

        cols = list(dict.fromkeys([x_col, y_col] + ([color_col] if color_col else [])))
        work = frame[cols].copy()
        work[x_col] = _to_datetime(work[x_col], x_col) if types[x_col] == "datetime" else _to_numeric(work[x_col], x_col)
        work[y_col] = _to_numeric(work[y_col], y_col)
        work = work.dropna(subset=[x_col, y_col])
        if work.empty:
            raise ValueError("No valid paired observations remain for the selected X and Y columns.")
        if len(work) > 3000:
            work = work.sample(3000, random_state=42)
            warnings.append("Sampled 3,000 points for interactive rendering.")
        rows_plotted = int(len(work))

        if color_col and types[color_col] != "numerical":
            work[color_col] = work[color_col].astype("string").fillna("(Missing)")
            for group_name in work[color_col].value_counts().head(10).index.tolist():
                sub = work[work[color_col] == group_name]
                fig.add_trace(
                    go.Scatter(
                        x=sub[x_col].tolist(),
                        y=sub[y_col].tolist(),
                        mode="markers",
                        name=str(group_name),
                        marker={"size": 7, "opacity": 0.8},
                    )
                )
        else:
            marker: dict[str, Any] = {"size": 7, "opacity": 0.8}
            if color_col and types[color_col] == "numerical":
                c_vals = pd.to_numeric(work[color_col], errors="coerce")
                marker.update({"color": c_vals.tolist(), "colorscale": "Viridis", "showscale": True})
            fig.add_trace(
                go.Scatter(
                    x=work[x_col].tolist(),
                    y=work[y_col].tolist(),
                    mode="markers",
                    name=f"{y_col} vs {x_col}",
                    marker=marker,
                )
            )

        title = title or f"{y_col} vs {x_col}"
        x_label = x_label or x_col
        y_label = y_label or y_col

    elif chart_type == "histogram":
        x_col = _require_col(frame, x_col, "value column")
        if types[x_col] != "numerical":
            raise ValueError(
                f"Histograms require a numerical field. '{x_col}' is {types[x_col]} — use a Bar chart instead."
            )
        bins = max(4, min(80, int(config.get("bins", 20))))
        cols = list(dict.fromkeys([x_col] + ([color_col] if color_col else [])))
        work = frame[cols].copy()
        work[x_col] = _to_numeric(work[x_col], x_col)
        work = work.dropna(subset=[x_col])
        if work.empty:
            raise ValueError(f"Column '{x_col}' has no numeric values to plot.")
        rows_plotted = int(len(work))

        if color_col:
            work[color_col] = work[color_col].astype("string").fillna("(Missing)")
            for group_name in work[color_col].value_counts().head(8).index.tolist():
                sub = work[work[color_col] == group_name]
                fig.add_trace(
                    go.Histogram(
                        x=sub[x_col].tolist(),
                        nbinsx=bins,
                        opacity=0.68,
                        name=str(group_name),
                    )
                )
            fig.update_layout(barmode="overlay")
        else:
            fig.add_trace(go.Histogram(x=work[x_col].tolist(), nbinsx=bins, name=x_col))

        title = title or f"Distribution of {x_col}"
        x_label = x_label or x_col
        y_label = y_label or "Frequency"

    elif chart_type in {"box", "violin"}:
        y_col = _require_col(frame, y_col or x_col, "Y-axis numerical field")
        if types[y_col] != "numerical":
            raise ValueError(f"Box plots require a numerical value field. '{y_col}' is {types[y_col]}.")
        group_col = x_col if x_col and x_col != y_col else color_col
        cols = list(dict.fromkeys([y_col] + ([group_col] if group_col else [])))
        work = frame[cols].copy()
        work[y_col] = _to_numeric(work[y_col], y_col)
        work = work.dropna(subset=[y_col])
        if work.empty:
            raise ValueError(f"Column '{y_col}' has no numeric values to plot.")
        rows_plotted = int(len(work))

        if group_col:
            work[group_col] = work[group_col].astype("string").fillna("(Missing)")
            top_groups = work[group_col].value_counts().head(20).index.tolist()
            if work[group_col].nunique() > 20:
                warnings.append(f"Showing top 20 '{group_col}' groups.")
            for group_name in top_groups:
                sub = work[work[group_col] == group_name]
                if chart_type == "violin":
                    fig.add_trace(go.Violin(y=sub[y_col].tolist(), name=str(group_name), box_visible=True, meanline_visible=True))
                else:
                    fig.add_trace(go.Box(y=sub[y_col].tolist(), name=str(group_name), boxmean=True))
            x_label = x_label or group_col
        else:
            if chart_type == "violin":
                fig.add_trace(go.Violin(y=work[y_col].tolist(), name=y_col, box_visible=True, meanline_visible=True))
            else:
                fig.add_trace(go.Box(y=work[y_col].tolist(), name=y_col, boxmean=True))
            x_label = x_label or y_col

        title = title or (f"{y_col} by {group_col}" if group_col else f"Box plot of {y_col}")
        y_label = y_label or y_col

    elif chart_type == "heatmap":
        requested = [str(col) for col in (config.get("columns") or []) if col]
        numeric_cols = [col for col, kind in types.items() if kind == "numerical"]
        if requested:
            missing = [col for col in requested if col not in frame.columns]
            if missing:
                raise ValueError(f"Unknown column(s): {', '.join(missing)}")
            non_numeric = [col for col in requested if types[col] != "numerical"]
            if non_numeric:
                raise ValueError(
                    f"Correlation heatmap only supports numerical columns; remove {', '.join(non_numeric)}."
                )
            selected = requested
        else:
            selected = numeric_cols[:20]

        if len(selected) < 2:
            raise ValueError("Select at least two numerical columns to build a correlation heatmap.")

        numeric_df = frame[selected].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
        corr = numeric_df.corr().round(3).fillna(0)
        rows_plotted = int(len(numeric_df.dropna(how="all")))
        fig.add_trace(
            go.Heatmap(
                z=corr.values.tolist(),
                x=list(corr.columns),
                y=list(corr.index),
                zmin=-1,
                zmax=1,
                colorscale="RdBu",
                reversescale=True,
                text=corr.round(2).values.tolist(),
                texttemplate="%{text}",
                hovertemplate="%{x} × %{y}<br>r = %{z:.3f}<extra></extra>",
            )
        )
        title = title or "Correlation heatmap"
        x_label = x_label or "Variables"
        y_label = y_label or "Variables"

    elif chart_type == "pair":
        requested = [str(col) for col in (config.get("columns") or []) if col]
        selected = [col for col in requested if col in frame.columns and types.get(col) == "numerical"]
        if len(selected) < 2 or len(selected) > 5:
            raise ValueError("Pair plots require 2 to 5 selected numerical columns.")
        work = frame[selected].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        if len(work) > 1500:
            work = work.sample(1500, random_state=42)
            warnings.append("Sampled 1,500 rows for the pair plot.")
        dimensions = [{"label": col, "values": work[col].tolist()} for col in selected]
        fig.add_trace(go.Splom(dimensions=dimensions, diagonal={"visible": True}, marker={"size": 4, "opacity": 0.6}))
        rows_plotted = int(len(work))
        title = title or "Pair plot"

    elif chart_type in {"table", "summary_table"}:
        requested = [str(col) for col in (config.get("columns") or []) if col]
        columns = [col for col in requested if col in frame.columns]
        if not columns:
            raise ValueError("Select at least one column for the table.")
        if chart_type == "table":
            sample = frame[columns].head(100).copy().astype("string").fillna("(Missing)")
            fig.add_trace(go.Table(header={"values": columns}, cells={"values": [sample[col].tolist() for col in columns]}))
            rows_plotted = len(sample)
            title = title or "Dataset table preview"
        else:
            numeric_columns = [col for col in columns if types[col] == "numerical"]
            if not numeric_columns:
                raise ValueError("Select at least one numerical column for a summary statistics table.")
            summary = frame[numeric_columns].apply(pd.to_numeric, errors="coerce").describe().round(4)
            fig.add_trace(go.Table(header={"values": ["Statistic", *numeric_columns]}, cells={"values": [summary.index.tolist(), *[summary[col].tolist() for col in numeric_columns]]}))
            rows_plotted = len(summary)
            title = title or "Descriptive statistics"

    _apply_layout(
        fig,
        title=title,
        x_label=x_label,
        y_label=y_label,
        show_legend=show_legend,
        theme=theme,
        is_pie=(chart_type in {"pie", "donut"}),
        is_table=(chart_type in {"table", "summary_table"}),
    )
    if chart_type in {"table", "summary_table"}:
        fig.update_layout(margin={"l": 12, "r": 12, "t": 58, "b": 12})
    fig.update_layout(colorway=_PALETTES[palette])

    return {
        "figure": json.loads(fig.to_json()),
        "summary": {
            "chart_type": chart_type,
            "title": title,
            "rows_plotted": rows_plotted,
        },
        "warnings": warnings,
    }
