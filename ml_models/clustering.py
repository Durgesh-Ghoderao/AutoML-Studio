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

def _train_clustering_with_artifacts(df, input_cols):
    missing_columns = [column for column in input_cols if column not in df.columns]
    if missing_columns:
        raise ValueError(f"Columns not found: {missing_columns}")

    selected_df = df[input_cols].dropna().reset_index(drop=True)
    X = preprocess_data(selected_df)

    model = KMeans(n_clusters=3, random_state=42, n_init=10)
    clusters = model.fit_predict(X)

    output_df = selected_df.copy()
    output_df["Predicted"] = clusters

    output_filename = _save_output(output_df)

    graph_base64 = None
    if X.shape[1] >= 2:
        with PLOT_LOCK:
            fig, ax = plt.subplots(figsize=(8, 5))
            ax.scatter(X.iloc[:, 0], X.iloc[:, 1], c=clusters, cmap="viridis", s=24)
            ax.set_title("Cluster Visualization (Sample View)")
            ax.set_xlabel("Feature 1")
            ax.set_ylabel("Feature 2")
            fig.tight_layout()
            graph_base64 = _encode_figure(fig)

    metrics = {}
    if len(set(clusters)) > 1 and len(set(clusters)) < len(clusters):
        try:
            metrics["Silhouette Score"] = float(silhouette_score(X, clusters))
        except ValueError:
            pass

    return {
        "problem_type": "clustering",
        "model": "KMeans",
        "best_model": "KMeans",
        "score": "N/A",
        "metrics": metrics,
        "comparison": [],
        "dataset": _dataset_summary(df, input_cols, ""),
        "preprocessing": ["Rows missing selected features were excluded.",
                          "Categorical input columns were one-hot encoded."],
        "cluster_counts": {str(key): int(value) for key, value in
                           pd.Series(clusters).value_counts().sort_index().items()},
        "explanation": _explanation("clustering", df, "", clusters.tolist()),
        "graph": graph_base64,
        "download_file": output_filename,
        "download": output_filename,
        "predictions": clusters.tolist()[:10],
    }
