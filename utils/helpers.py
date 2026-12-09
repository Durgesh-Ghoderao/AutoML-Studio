from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math

import pandas as pd


def parse_input_columns(payload_input_cols):
    if isinstance(payload_input_cols, list):
        return [str(column).strip() for column in payload_input_cols if str(column).strip()]
    if isinstance(payload_input_cols, str):
        return [column.strip() for column in payload_input_cols.split(",") if column.strip()]
    return []


def format_score(score):
    if score < 0:
        return "Poor"
    return f"{round(score * 100, 2)}%"


def dataset_summary(df, input_cols, target_col):
    return {"rows": int(df.shape[0]), "columns": int(df.shape[1]),
            "target_column": target_col or "Not applicable", "selected_features": input_cols}


def feature_importance(model, feature_names):
    importances = getattr(model, "feature_importances_", None)
    if importances is None and hasattr(model, "coef_"):
        importances = abs(model.coef_).mean(axis=0)
    if importances is None:
        return []
    ranked = sorted(zip(feature_names, importances), key=lambda item: float(item[1]), reverse=True)
    return [{"feature": str(name), "importance": float(value)} for name, value in ranked[:20]]


def _simple_number(value):
    """Format larger continuous values as whole numbers, retaining small-value precision."""
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            return str(value), number, number
    except (InvalidOperation, ValueError, TypeError):
        return str(value), None, None

    if abs(number) >= 10:
        rounded = number.to_integral_value(rounding=ROUND_HALF_UP)
        return f"{rounded:,.0f}", number, rounded
    readable = f"{number:,.2f}".rstrip("0").rstrip(".")
    return readable, number, number


def _rounding_note(value):
    shown, original, rounded = _simple_number(value)
    if original is None or rounded is None or abs(original) < 10:
        return ""
    if original == rounded:
        return f"The predicted value is {shown}. Rounding does not change the result."
    fraction = abs(original - int(original))
    if fraction <= Decimal("0.25"):
        return (f"The predicted value is approximately {shown}. Rounding the decimal portion "
                "does not make a significant difference to the result.")
    return (f"The predicted value is approximately {shown}. This is a rounded representation "
            "of the model's original result, not a different prediction.")


def explanation(problem_type, df, target_col, predictions, input_cols=None, non_technical=False):
    if problem_type == "regression":
        comparable_columns = list(dict.fromkeys((input_cols or []) + [target_col]))
        comparable = df.loc[:, comparable_columns].dropna()
        historical = pd.to_numeric(comparable[target_col], errors="coerce").dropna()
        predicted = pd.to_numeric(pd.Series(predictions), errors="coerce").dropna()
        if predicted.empty:
            return "The model did not produce numeric predictions that can be summarized."
        predicted_mean = float(predicted.mean())
        format_value = (lambda value: _simple_number(value)[0]) if non_technical else (lambda value: f"{value:,.2f}")
        rounding_note = _rounding_note(predicted.iloc[0]) if non_technical else ""
        if historical.empty:
            summary = (f"The model's average predicted {target_col} across {len(predicted)} records is "
                       f"{format_value(predicted_mean)}. A historical average could not be calculated from "
                       "the uploaded target values.")
            return f"{summary} {rounding_note}".strip()
        historical_mean = float(historical.mean())
        difference = predicted_mean - historical_mean
        direction = "higher" if difference > 0 else "lower" if difference < 0 else "the same as"
        comparison = (f" This is {format_value(abs(difference))} {direction} the historical average."
                      if difference else " This matches the historical average.")
        summary = (f"Across the {len(predicted)} records with model predictions, the historical "
                   f"average {target_col} was {format_value(historical_mean)}. The model's average predicted "
                   f"{target_col} for these records is {format_value(predicted_mean)}.{comparison}")
        return f"{summary} {rounding_note}".strip()
    if problem_type == "classification":
        if not predictions:
            return "The model did not return a predicted category to summarize."
        counts = pd.Series(predictions).value_counts(dropna=True)
        if counts.empty:
            return "The model did not return a predicted category to summarize."
        category = counts.index[0]
        return (f"The model assigned {len(predictions)} records to categories. The most common "
                f"predicted category is {category} ({int(counts.iloc[0])} records). These are "
                "model predictions, not confirmed outcomes.")
    counts = pd.Series(predictions).value_counts().sort_index()
    if counts.empty:
        return "The clustering model did not return any cluster assignments."
    largest = counts.idxmax()
    return (f"The model grouped {len(predictions)} records into {len(counts)} clusters. "
            f"The largest group is Cluster {largest}, with {int(counts.loc[largest])} records.")


def json_value(value):
    if value is None or value is pd.NA:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value if isinstance(value, (str, int, float, bool)) else str(value)
