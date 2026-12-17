"""Leakage-aware local model training and evaluation."""

from __future__ import annotations

from typing import Any

import pandas as pd


def train_model(
    frame: pd.DataFrame,
    *,
    task: str,
    target: str,
    features: list[str],
    algorithm: str,
    test_size: float,
    cross_validation_folds: int = 0,
    numeric_imputation: str = "median",
    categorical_imputation: str = "most_frequent",
    scaling: str = "standard",
) -> tuple[Any, dict[str, Any]]:
    """Fit preprocessing inside a train/test pipeline and return test metrics."""
    if task not in {"classification", "regression"}:
        raise ValueError("Choose classification or regression.")
    if numeric_imputation not in {"mean", "median"} or categorical_imputation not in {"most_frequent", "constant"} or scaling not in {"none", "standard", "minmax"}:
        raise ValueError("Choose supported numeric imputation, category imputation, and scaling settings.")
    if algorithm not in {"logistic_regression", "linear_regression", "random_forest", "decision_tree"}:
        raise ValueError("Choose a supported model algorithm.")
    if target not in frame.columns or target in features:
        raise ValueError("Choose an available target that is not also a feature.")
    if not features or len(features) > 40 or set(features) - set(frame.columns):
        raise ValueError("Select between 1 and 40 available feature columns.")

    data = frame[features + [target]].dropna(subset=[target])
    if len(data) < 20:
        raise ValueError("At least 20 labeled rows are required for a train/test split.")

    X = data[features].copy()
    y = data[target]
    numeric_columns = X.select_dtypes(include=["number"]).columns.tolist()
    categorical_columns = [column for column in X.columns if column not in numeric_columns]

    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler, MinMaxScaler
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import (
        accuracy_score,
        confusion_matrix,
        f1_score,
        mean_absolute_error,
        mean_squared_error,
        precision_score,
        r2_score,
        recall_score,
        roc_auc_score,
    )

    transformers = []
    if numeric_columns:
        numeric_steps = [("imputer", SimpleImputer(strategy=numeric_imputation))]
        if scaling != "none":
            numeric_steps.append(("scale", StandardScaler() if scaling == "standard" else MinMaxScaler()))
        numeric_pipeline = Pipeline(numeric_steps)
        transformers.append(("numeric", numeric_pipeline, numeric_columns))
    if categorical_columns:
        category_pipeline = Pipeline(
            [
                ("imputer", SimpleImputer(strategy=categorical_imputation, fill_value="missing" if categorical_imputation == "constant" else None)),
                ("encode", OneHotEncoder(handle_unknown="ignore", max_categories=100)),
            ]
        )
        transformers.append(("category", category_pipeline, categorical_columns))
    preprocessor = ColumnTransformer(transformers, remainder="drop")

    if task == "classification":
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.linear_model import LogisticRegression
        from sklearn.tree import DecisionTreeClassifier

        estimators = {
            "logistic_regression": LogisticRegression(max_iter=500),
            "random_forest": RandomForestClassifier(
                n_estimators=150, random_state=42, n_jobs=1
            ),
            "decision_tree": DecisionTreeClassifier(random_state=42),
        }
        estimator = estimators.get(algorithm)
        if estimator is None:
            raise ValueError("Linear regression is not a classification model.")
        class_counts = y.value_counts()
        stratify = y if y.nunique() <= 20 and class_counts.min() >= 2 else None
    else:
        from sklearn.ensemble import RandomForestRegressor
        from sklearn.linear_model import LinearRegression
        from sklearn.tree import DecisionTreeRegressor

        estimators = {
            "linear_regression": LinearRegression(),
            "random_forest": RandomForestRegressor(
                n_estimators=150, random_state=42, n_jobs=1
            ),
            "decision_tree": DecisionTreeRegressor(random_state=42),
        }
        estimator = estimators.get(algorithm)
        if estimator is None:
            raise ValueError("Logistic regression is a classification model.")
        stratify = None

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=42,
        stratify=stratify,
    )
    model = Pipeline(
        [
            ("preprocess", preprocessor),
            ("estimator", estimator),
        ]
    )
    model.fit(X_train, y_train)
    prediction = model.predict(X_test)
    estimator = model.named_steps["estimator"]
    try:
        transformed_names = model.named_steps["preprocess"].get_feature_names_out()
        importance_values = getattr(estimator, "feature_importances_", None)
        if importance_values is None and hasattr(estimator, "coef_"):
            coefficients = abs(estimator.coef_)
            importance_values = (
                coefficients
                if coefficients.ndim == 1
                else coefficients.mean(axis=0)
            )
        feature_importance = sorted(
            [{"feature": str(name), "importance": round(float(value), 6)} for name, value in zip(transformed_names, importance_values)],
            key=lambda item: item["importance"], reverse=True,
        )[:30] if importance_values is not None else []
    except (AttributeError, ValueError):
        feature_importance = []

    if task == "classification":
        metrics: dict[str, Any] = {
            "accuracy": round(float(accuracy_score(y_test, prediction)), 4),
            "f1_weighted": round(
                float(f1_score(y_test, prediction, average="weighted", zero_division=0)),
                4,
            ),
            "precision_weighted": round(
                float(precision_score(y_test, prediction, average="weighted", zero_division=0)),
                4,
            ),
            "recall_weighted": round(
                float(recall_score(y_test, prediction, average="weighted", zero_division=0)),
                4,
            ),
            "classes": [str(value) for value in model.classes_],
            "confusion_matrix": confusion_matrix(
                y_test, prediction, labels=model.classes_
            ).tolist(),
            "feature_importance": feature_importance,
        }
        if hasattr(model, "predict_proba") and len(model.classes_) >= 2:
            try:
                probabilities = model.predict_proba(X_test)
                metrics["roc_auc"] = round(float(roc_auc_score(y_test, probabilities[:, 1], labels=model.classes_) if len(model.classes_) == 2 else roc_auc_score(y_test, probabilities, labels=model.classes_, multi_class="ovr", average="weighted")), 4)
                if len(model.classes_) == 2:
                    metrics["roc_curve"] = _roc_points(y_test, probabilities[:, 1], model.classes_[1])
            except ValueError:
                metrics["roc_auc"] = None
    else:
        metrics = {
            "mae": round(float(mean_absolute_error(y_test, prediction)), 4),
            "rmse": round(float(mean_squared_error(y_test, prediction) ** 0.5), 4),
            "r2": round(float(r2_score(y_test, prediction)), 4),
            "actual_predicted": [[round(float(actual), 6), round(float(predicted), 6)] for actual, predicted in zip(y_test.iloc[:500], prediction[:500])],
            "residuals": [round(float(actual - predicted), 6) for actual, predicted in zip(y_test.iloc[:500], prediction[:500])],
            "residual_plot": [[round(float(predicted), 6), round(float(actual - predicted), 6)] for actual, predicted in zip(y_test.iloc[:500], prediction[:500])],
            "feature_importance": feature_importance,
        }

    if cross_validation_folds:
        folds = max(2, min(10, int(cross_validation_folds)))
        from sklearn.model_selection import cross_val_score, StratifiedKFold, KFold
        if task == "classification":
            minimum_class_size = int(y.value_counts().min())
            if minimum_class_size < 2:
                raise ValueError("Cross-validation needs at least two training examples for each target class.")
            folds = min(folds, minimum_class_size)
            cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=42)
        else:
            folds = min(folds, len(y))
            cv = KFold(n_splits=folds, shuffle=True, random_state=42)
        scores = cross_val_score(model, X, y, cv=cv, scoring="accuracy" if task == "classification" else "r2", n_jobs=1)
        metrics["cross_validation"] = {"metric": "accuracy" if task == "classification" else "r2", "folds": folds, "scores": [round(float(score), 4) for score in scores], "mean": round(float(scores.mean()), 4), "std": round(float(scores.std()), 4)}

    metrics.update(
        {
            "train_rows": int(len(X_train)),
            "test_rows": int(len(X_test)),
            "rows_used": int(len(data)),
            "feature_count": len(features),
            "preprocessing": {"numeric_imputation": numeric_imputation, "categorical_imputation": categorical_imputation, "scaling": scaling, "categorical_encoding": "one_hot"},
        }
    )
    return model, metrics


def _roc_points(y_true: pd.Series, probability: Any, positive_class: Any) -> dict[str, list[float]]:
    from sklearn.metrics import roc_curve
    import numpy as np
    binary = (y_true == positive_class).astype(int)
    false_positive, true_positive, _ = roc_curve(binary, probability)
    # Bound the persisted graph payload while retaining curve endpoints.
    indices = np.linspace(0, len(false_positive) - 1, min(200, len(false_positive))).astype(int)
    return {"fpr": false_positive[indices].round(5).tolist(), "tpr": true_positive[indices].round(5).tolist()}
