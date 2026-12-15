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
) -> tuple[Any, dict[str, Any]]:
    """Fit preprocessing inside a train/test pipeline and return test metrics."""
    if task not in {"classification", "regression"}:
        raise ValueError("Choose classification or regression.")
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
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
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
    )

    transformers = []
    if numeric_columns:
        numeric_pipeline = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scale", StandardScaler()),
            ]
        )
        transformers.append(("numeric", numeric_pipeline, numeric_columns))
    if categorical_columns:
        category_pipeline = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="most_frequent")),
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
        }
    else:
        metrics = {
            "mae": round(float(mean_absolute_error(y_test, prediction)), 4),
            "rmse": round(float(mean_squared_error(y_test, prediction) ** 0.5), 4),
            "r2": round(float(r2_score(y_test, prediction)), 4),
        }

    metrics.update(
        {
            "train_rows": int(len(X_train)),
            "test_rows": int(len(X_test)),
            "rows_used": int(len(data)),
            "feature_count": len(features),
        }
    )
    return model, metrics
