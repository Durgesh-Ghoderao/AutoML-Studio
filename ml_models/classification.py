from io import BytesIO

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, mean_absolute_error, mean_squared_error, precision_score, r2_score, recall_score, silhouette_score)
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeRegressor

from ml_models.preprocessing import preprocess_data
from services.file_service import encode_figure, save_prediction_output
from utils.matplotlib_backend import PLOT_LOCK, plt
from utils.helpers import dataset_summary, explanation, feature_importance, format_score

_save_output = save_prediction_output
_encode_figure = encode_figure
_dataset_summary = dataset_summary
_explanation = explanation
_feature_importance = feature_importance
_format_score = format_score

def _train_classification_with_artifacts(df, input_cols, target_col):
    missing_columns = [column for column in input_cols if column not in df.columns]
    if missing_columns:
        raise ValueError(f"Columns not found: {missing_columns}")
    if target_col not in df.columns:
        raise ValueError("Target column not found in dataset")

    X = df[input_cols]
    y = df[target_col]

    combined_df = X.copy()
    combined_df["__target__"] = y
    combined_df = combined_df.dropna()

    y = combined_df["__target__"]
    if y.nunique() < 2:
        raise ValueError("Classification requires at least two target categories.")
    X = preprocess_data(combined_df.drop(columns=["__target__"]))

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )

    rf_model = RandomForestClassifier(random_state=42)
    rf_model.fit(X_train, y_train)
    rf_predictions = rf_model.predict(X_test)
    rf_score = accuracy_score(y_test, rf_predictions)

    logistic_model = LogisticRegression(max_iter=1000)
    logistic_model.fit(X_train, y_train)
    logistic_predictions = logistic_model.predict(X_test)
    logistic_score = accuracy_score(y_test, logistic_predictions)

    comparison = [
        {"model": "RandomForest", "accuracy": float(rf_score)},
        {"model": "LogisticRegression", "accuracy": float(logistic_score)},
    ]
    if rf_score >= logistic_score:
        best_model_name = "RandomForest"
        best_model = rf_model
        y_pred_test = rf_predictions
        best_score = rf_score
    else:
        best_model_name = "LogisticRegression"
        best_model = logistic_model
        y_pred_test = logistic_predictions
        best_score = logistic_score

    full_predictions = best_model.predict(X)

    output_df = combined_df.drop(columns=["__target__"]).copy()
    output_df[target_col] = y.values
    output_df["Predicted_Value"] = full_predictions
    output_filename = _save_output(output_df)

    labels = best_model.classes_
    matrix = confusion_matrix(y_test, y_pred_test, labels=labels)
    sample_size = min(50, len(y_test))
    with PLOT_LOCK:
        fig, ax = plt.subplots(figsize=(max(6, len(labels) * 0.65), max(5, len(labels) * 0.55)))
        image = ax.imshow(matrix, cmap="Purples")
        fig.colorbar(image, ax=ax, label="Records")
        ax.set_xticks(range(len(labels)), labels, rotation=45, ha="right")
        ax.set_yticks(range(len(labels)), labels)
        ax.set_xlabel("Predicted category")
        ax.set_ylabel("Actual category")
        ax.set_title("Confusion Matrix (evaluation data)")
        for row in range(matrix.shape[0]):
            for column in range(matrix.shape[1]):
                ax.text(column, row, str(matrix[row, column]), ha="center", va="center")
        fig.tight_layout()
        graph_base64 = _encode_figure(fig)
    probabilities = None
    if hasattr(best_model, "predict_proba"):
        probabilities = best_model.predict_proba(X_test)
    confidence = float(probabilities.max(axis=1).mean()) if probabilities is not None else None
    metrics = {
        "Accuracy": float(accuracy_score(y_test, y_pred_test)),
        "Precision (weighted)": float(precision_score(y_test, y_pred_test, average="weighted", zero_division=0)),
        "Recall (weighted)": float(recall_score(y_test, y_pred_test, average="weighted", zero_division=0)),
        "F1-score (weighted)": float(f1_score(y_test, y_pred_test, average="weighted", zero_division=0)),
    }

    return {
        "problem_type": "classification",
        "model": best_model_name,
        "best_model": best_model_name,
        "score": _format_score(best_score),
        "metrics": metrics,
        "comparison": comparison,
        "confusion_matrix": {"labels": [str(label) for label in labels], "values": matrix.tolist()},
        "dataset": _dataset_summary(df, input_cols, target_col),
        "preprocessing": ["Rows missing selected features or target were excluded.",
                          "Categorical input columns were one-hot encoded."],
        "feature_importance": _feature_importance(best_model, X.columns),
        "explanation": _explanation("classification", df, target_col, full_predictions.tolist()),
        "average_confidence": confidence,
        "graph": graph_base64,
        "download_file": output_filename,
        "download": output_filename,
        "predictions": full_predictions.tolist()[:10],
        "actual_evaluation": {"actual": y_test.astype(str).tolist()[:sample_size],
                              "predicted": pd.Series(y_pred_test).astype(str).tolist()[:sample_size]},
    }
