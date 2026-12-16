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

    numeric_statistics: dict[str, dict[str, float]] = {}
    outlier_analysis: list[dict[str, Any]] = []
    interpretations: list[str] = []
    for column in numeric_columns[:30]:
        values = pd.to_numeric(frame[column], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        if values.empty:
            continue
        stats = values.describe(percentiles=[0.25, 0.5, 0.75])
        numeric_statistics[column] = {key: round(float(stats[key]), 5) if pd.notna(stats[key]) else None for key in ("mean", "std", "min", "25%", "50%", "75%", "max")}
        lower, upper = float(stats["25%"] - 1.5 * (stats["75%"] - stats["25%"])), float(stats["75%"] + 1.5 * (stats["75%"] - stats["25%"]))
        outlier_count = int(((values < lower) | (values > upper)).sum())
        outlier_analysis.append({"column": column, "count": outlier_count, "lower_bound": round(lower, 5), "upper_bound": round(upper, 5)})
        if values.std(ddof=0) == 0:
            interpretations.append(f"{column} is constant across its valid values.")
        elif values.skew() > 1:
            interpretations.append(f"{column} has a strongly right-skewed distribution.")
        elif values.skew() < -1:
            interpretations.append(f"{column} has a strongly left-skewed distribution.")
    missing = frame.isna().sum()
    missing_analysis = [{"column": str(column), "count": int(count), "percent": round(float(count / max(len(frame), 1) * 100), 2)} for column, count in missing.items() if count]
    duplicate_rows = int(frame.duplicated().sum())
    if duplicate_rows:
        interpretations.append(f"{duplicate_rows:,} exact duplicate rows were found.")
    if missing_analysis:
        highest = max(missing_analysis, key=lambda item: item["percent"])
        interpretations.append(f"{highest['column']} has the most missing values ({highest['percent']}%).")
    if correlations:
        pairs = [(abs(value), left, right, value) for left, row in correlations.items() for right, value in row.items() if left < right]
        if pairs:
            strength, left, right, value = max(pairs)
            if strength >= 0.7:
                interpretations.append(f"{left} and {right} have a strong {'positive' if value > 0 else 'negative'} Pearson relationship (r={value:.2f}).")
    trend_analysis = []
    for date_column in datetime_columns[:5]:
        dates = pd.to_datetime(frame[date_column], errors="coerce")
        for value_column in numeric_columns[:5]:
            values = pd.to_numeric(frame[value_column], errors="coerce")
            trend = pd.DataFrame({"date": dates, "value": values}).dropna().set_index("date")
            if len(trend) < 3:
                continue
            monthly = trend.resample("MS")["value"].mean().dropna()
            if len(monthly) < 2:
                continue
            direction = "increasing" if monthly.iloc[-1] > monthly.iloc[0] else "decreasing" if monthly.iloc[-1] < monthly.iloc[0] else "flat"
            trend_analysis.append({"date_column": date_column, "value_column": value_column, "period": "month", "direction": direction, "points": [{"date": date.isoformat(), "mean": round(float(value), 5)} for date, value in monthly.tail(36).items()]})
            if len(trend_analysis) >= 5:
                break

    return {
        "rows": int(len(frame)),
        "fields": fields,
        "numeric_columns": numeric_columns,
        "categorical_columns": categorical_columns,
        "datetime_columns": datetime_columns,
        "distributions": distributions,
        "category_options": category_options,
        "correlations": correlations,
        "numeric_statistics": numeric_statistics,
        "outlier_analysis": outlier_analysis,
        "missing_analysis": missing_analysis,
        "duplicate_rows": duplicate_rows,
        "automated_summary": interpretations[:12] or ["No strong skew, missingness, or pairwise correlation patterns were detected in the inspected fields."],
        "trend_analysis": trend_analysis,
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

    if method in {"correlation", "pearson", "spearman", "kendall", "covariance", "multicollinearity"}:
        if numeric.shape[1] < 2:
            raise ValueError("Select at least two numeric features.")
        correlation_method = method if method in {"pearson", "spearman", "kendall"} else str(parameters.get("correlation_method", "pearson"))
        if method == "covariance":
            result["matrix"] = numeric.cov().round(4).fillna(0).to_dict()
        elif method == "multicollinearity":
            corr = numeric.corr().abs()
            result["correlated_pairs"] = [{"left": str(left), "right": str(right), "correlation": round(float(corr.loc[left, right]), 4)} for index, left in enumerate(corr.columns) for right in corr.columns[index + 1:] if corr.loc[left, right] >= 0.7]
            standardized = (numeric - numeric.mean()) / numeric.std(ddof=0).replace(0, 1)
            matrix = standardized.to_numpy()
            vif = {}
            for index, name in enumerate(numeric.columns):
                y = matrix[:, index]
                x = np.delete(matrix, index, axis=1)
                coefficients = np.linalg.lstsq(x, y, rcond=None)[0]
                residual = y - x @ coefficients
                r2 = 1 - (residual @ residual / max(float(((y - y.mean()) ** 2).sum()), 1e-12))
                vif[str(name)] = round(float(1 / max(1 - r2, 1e-9)), 4)
            result["vif"] = vif
        else:
            if correlation_method not in {"pearson", "spearman", "kendall"}:
                raise ValueError("Choose Pearson, Spearman, or Kendall correlation.")
            result["correlation_method"] = correlation_method
            result["matrix"] = numeric.corr(method=correlation_method).round(4).fillna(0).to_dict()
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
    elif method in {"tsne", "umap"}:
        from sklearn.preprocessing import StandardScaler
        scaled = StandardScaler().fit_transform(numeric)
        components = max(2, min(3, int(parameters.get("components", 2))))
        if method == "tsne":
            from sklearn.manifold import TSNE
            if len(scaled) < 3:
                raise ValueError("t-SNE requires at least three complete rows.")
            perplexity = min(float(parameters.get("perplexity", 30)), max(2, len(scaled) - 1))
            coordinates = TSNE(n_components=components, perplexity=perplexity, random_state=42, init="pca", learning_rate="auto").fit_transform(scaled)
            result["perplexity"] = perplexity
        else:
            try:
                import umap
            except ImportError as error:
                raise ValueError("UMAP requires umap-learn. Install project requirements and restart PyBI.") from error
            coordinates = umap.UMAP(n_components=components, random_state=42, n_jobs=1).fit_transform(scaled)
        result.update({"components": components, "coordinates": [[round(float(value), 5) for value in row] for row in coordinates[:500]], "sampled_rows": min(500, len(coordinates))})
    elif method in {"kmeans", "dbscan"}:
        from sklearn.cluster import KMeans
        from sklearn.cluster import DBSCAN
        from sklearn.preprocessing import StandardScaler
        scaled = StandardScaler().fit_transform(numeric)
        if method == "kmeans":
            requested = int(parameters.get("clusters", 3))
            model = KMeans(n_clusters=max(2, min(10, requested, len(numeric))), random_state=42, n_init=10)
            labels = model.fit_predict(scaled)
            result["inertia"] = round(float(model.inertia_), 4)
        else:
            model = DBSCAN(eps=float(parameters.get("eps", 0.5)), min_samples=int(parameters.get("min_samples", 5)))
            labels = model.fit_predict(scaled)
            result["noise_points"] = int((labels == -1).sum())
        result.update({"clusters": int(len(set(labels) - {-1})), "counts": {str(int(label)): int(count) for label, count in pd.Series(labels).value_counts().sort_index().items()}, "labels": labels[:500].astype(int).tolist()})
    elif method == "outliers":
        from sklearn.ensemble import IsolationForest

        contamination = parameters.get("contamination", "auto")
        if contamination != "auto":
            contamination = float(contamination)
            if not 0.001 <= contamination <= 0.5:
                raise ValueError("Outlier contamination must be between 0.001 and 0.5.")
        model = IsolationForest(
            contamination=contamination,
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
    elif method in {"group_comparison", "hypothesis_test"}:
        from scipy import stats
        group_column = str(parameters.get("group_column", ""))
        value_column = str(parameters.get("value_column", ""))
        if group_column not in frame.columns or value_column not in frame.columns:
            raise ValueError("Choose an available group field and numerical value field.")
        group_values = [(str(label), pd.to_numeric(group[value_column], errors="coerce").dropna()) for label, group in frame.groupby(group_column, dropna=False)]
        group_values = [(label, values) for label, values in group_values if len(values)]
        if len(group_values) < 2:
            raise ValueError("At least two groups with valid numeric observations are required.")
        arrays = [values.to_numpy() for _, values in group_values]
        test = str(parameters.get("test", "welch"))
        if test == "welch": statistic, pvalue = stats.ttest_ind(arrays[0], arrays[1], equal_var=False)
        elif test == "mannwhitney": statistic, pvalue = stats.mannwhitneyu(arrays[0], arrays[1], alternative="two-sided")
        elif test == "anova": statistic, pvalue = stats.f_oneway(*arrays)
        elif test == "kruskal": statistic, pvalue = stats.kruskal(*arrays)
        else: raise ValueError("Choose Welch t-test, Mann–Whitney, ANOVA, or Kruskal–Wallis.")
        valid_pvalue = bool(np.isfinite(pvalue))
        result.update({"test": test, "statistic": round(float(statistic), 6) if np.isfinite(statistic) else None, "p_value": round(float(pvalue), 8) if valid_pvalue else None, "significant_at_05": bool(pvalue < 0.05) if valid_pvalue else None, "groups": [{"name": name, "count": int(len(values)), "mean": round(float(values.mean()), 5), "median": round(float(values.median()), 5)} for name, values in group_values]})
    elif method == "feature_importance":
        target = str(parameters.get("target", ""))
        task = str(parameters.get("task", "classification"))
        if target not in frame.columns or target in numeric.columns:
            raise ValueError("Choose a target field that is separate from the selected numeric features.")
        from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
        x = frame[list(numeric.columns)].replace([np.inf, -np.inf], np.nan)
        y = frame[target]
        valid = y.notna()
        x, y = x.loc[valid].fillna(x.median()), y.loc[valid]
        estimator = RandomForestClassifier if task == "classification" else RandomForestRegressor
        model = estimator(n_estimators=100, random_state=42, n_jobs=1).fit(x, y)
        result["target"] = target
        result["importance"] = sorted([{"feature": str(name), "importance": round(float(value), 5)} for name, value in zip(x.columns, model.feature_importances_)], key=lambda item: item["importance"], reverse=True)
    else:
        raise ValueError("Choose a supported statistical, dimensionality reduction, clustering, feature importance, or outlier method.")

    return result
