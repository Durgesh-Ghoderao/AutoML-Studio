from ml_models.classification import _train_classification_with_artifacts
from ml_models.clustering import _train_clustering_with_artifacts
from ml_models.regression import _train_regression_with_graph


def train_prediction(df, problem_type, input_cols, target_col, explanation_mode):
    if problem_type == "regression":
        result = _train_regression_with_graph(
            df, input_cols, target_col, non_technical=explanation_mode == "non-technical"
        )
    elif problem_type == "classification":
        result = _train_classification_with_artifacts(df, input_cols, target_col)
        if result.get("average_confidence") is not None:
            result["explanation"] += (
                f" The model's average confidence across its predictions was "
                f"{result['average_confidence']:.1%}; this is a model estimate, not a guarantee."
            )
    else:
        result = _train_clustering_with_artifacts(df, input_cols)
    result["explanation_mode"] = explanation_mode
    return result
