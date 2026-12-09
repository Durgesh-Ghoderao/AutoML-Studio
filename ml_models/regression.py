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

def _train_regression_with_graph(df, input_cols, target_col, non_technical=False):
    original_df = df.copy()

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

    y = pd.to_numeric(combined_df["__target__"], errors="coerce")
    valid = y.notna()
    combined_df = combined_df.loc[valid]
    y = y.loc[valid]
    if len(y) < 5:
        raise ValueError("At least five rows with numeric targets and complete inputs are required.")
    X = preprocess_data(combined_df.drop(columns=["__target__"]))

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )

    rf_model = RandomForestRegressor(random_state=42)
    rf_model.fit(X_train, y_train)
    rf_predictions = rf_model.predict(X_test)
    rf_score = r2_score(y_test, rf_predictions)

    decision_tree_model = DecisionTreeRegressor(random_state=42)
    decision_tree_model.fit(X_train, y_train)
    decision_tree_predictions = decision_tree_model.predict(X_test)
    decision_tree_score = r2_score(y_test, decision_tree_predictions)

    comparison = [
        {"model": "RandomForest", "R²": float(rf_score)},
        {"model": "DecisionTree", "R²": float(decision_tree_score)},
    ]
    if rf_score >= decision_tree_score:
        best_model_name = "RandomForest"
        best_model = rf_model
        test_predictions = rf_predictions
        best_score = rf_score
    else:
        best_model_name = "DecisionTree"
        best_model = decision_tree_model
        test_predictions = decision_tree_predictions
        best_score = decision_tree_score

    full_predictions = best_model.predict(X)

    output_df = combined_df.drop(columns=["__target__"]).copy()
    output_df[target_col] = y.values
    output_df["Predicted"] = full_predictions
    output_filename = _save_output(output_df)

    sample_size = min(50, len(y_test))
    with PLOT_LOCK:
        fig, ax = plt.subplots(figsize=(7, 6))
        ax.scatter(y_test.to_numpy()[:sample_size], test_predictions[:sample_size], alpha=0.75)
        bounds = [min(y_test.min(), min(test_predictions)), max(y_test.max(), max(test_predictions))]
        ax.plot(bounds, bounds, "--", color="#8B7CF6", label="Perfect prediction")
        ax.set_title("Actual vs Predicted (evaluation sample)")
        ax.set_xlabel(f"Actual {target_col}")
        ax.set_ylabel(f"Predicted {target_col}")
        ax.legend()
        fig.tight_layout()
        graph_base64 = _encode_figure(fig)

    metrics = {
        "MAE": float(mean_absolute_error(y_test, test_predictions)),
        "MSE": float(mean_squared_error(y_test, test_predictions)),
        "RMSE": float(mean_squared_error(y_test, test_predictions) ** 0.5),
        "R²": float(r2_score(y_test, test_predictions)),
    }

    return {
        "problem_type": "regression",
        "model": best_model_name,
        "score": _format_score(best_score),
        "metrics": metrics,
        "comparison": comparison,
        "dataset": _dataset_summary(df, input_cols, target_col),
        "preprocessing": ["Rows missing selected features or target were excluded.",
                          "Categorical input columns were one-hot encoded."],
        "feature_importance": _feature_importance(best_model, X.columns),
        "explanation": _explanation("regression", df, target_col, full_predictions.tolist(), input_cols,
                                    non_technical=non_technical),
        "graph": graph_base64,
        "download_file": output_filename,
        "predictions": full_predictions.tolist()[:10],
        "actual_evaluation": {"actual": y_test.tolist()[:sample_size],
                              "predicted": test_predictions.tolist()[:sample_size]},
    }
