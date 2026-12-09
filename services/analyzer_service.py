import re

import numpy as np
import pandas as pd

from services.duplicate_service import duplicate_records_page, duplicate_stats
from services.file_service import encode_figure
from services.dataset_service import _cell_is_blank
from utils.helpers import json_value
from utils.matplotlib_backend import PLOT_LOCK, plt

REGRESSION_WORDS = {"price", "salary", "amount", "sales", "revenue", "profit", "score", "quantity", "total", "cost", "value", "balance", "income", "weight", "rating"}
STRONG_CLASSIFICATION_WORDS = {"status", "fraud", "approved", "approval", "class", "label", "target", "outcome", "result", "churn", "flag", "decision", "species"}
WEAK_CLASSIFICATION_WORDS = {"category", "type", "segment", "level"}
IDENTIFIER_WORDS = {"id", "identifier", "uuid", "guid", "key"}
SUPPORTED_FEATURE_KINDS = {"numerical", "categorical"}


def _missing_mask(series):
    return series.isna() | series.map(_cell_is_blank)


def _name_tokens(name):
    expanded = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name))
    return set(token for token in re.split(r"[^a-zA-Z0-9]+", expanded.lower()) if token)


def _is_identifier(name, series, valid_values):
    tokens = _name_tokens(name)
    if tokens & IDENTIFIER_WORDS:
        return True
    if valid_values > 1 and not series.empty:
        unique_count = int(series.nunique(dropna=True))
        unique_ratio = unique_count / max(valid_values, 1)
        is_non_numeric = not pd.api.types.is_numeric_dtype(series.dtype)
        named_code = bool(tokens & {"code", "number", "serial", "no"})
        if unique_ratio >= 0.98 and unique_count >= 20 and (is_non_numeric or named_code):
            return True
    return False


def _looks_like_date(series):
    if not (pd.api.types.is_object_dtype(series.dtype) or pd.api.types.is_string_dtype(series.dtype)):
        return False
    candidates = series.dropna().astype(str).head(200)
    candidates = candidates[candidates.str.contains(r"[-/:T]|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b", case=False, regex=True)]
    if len(candidates) < 2:
        return False
    parsed = pd.to_datetime(candidates, errors="coerce", format="mixed")
    return float(parsed.notna().mean()) >= 0.8


def _column_kind(series):
    if pd.api.types.is_bool_dtype(series.dtype):
        return "categorical"
    if pd.api.types.is_numeric_dtype(series.dtype):
        return "numerical"
    if pd.api.types.is_datetime64_any_dtype(series.dtype) or _looks_like_date(series):
        return "date"
    if pd.api.types.is_object_dtype(series.dtype) or pd.api.types.is_string_dtype(series.dtype) or isinstance(series.dtype, pd.CategoricalDtype):
        return "categorical"
    return "other"


def _display_value(value, limit=100):
    value = json_value(value)
    if isinstance(value, str) and len(value) > limit:
        return value[:limit - 1] + "…"
    return value


def _column_analysis(dataframe, index):
    series = dataframe.iloc[:, index]
    name = str(dataframe.columns[index])
    missing = _missing_mask(series)
    valid = series.loc[~missing]
    kind = _column_kind(series)
    unique_count = int(valid.nunique(dropna=True))
    identifier = _is_identifier(name, valid, len(valid))
    info = {
        "index": index,
        "name": name,
        "dtype": str(series.dtype),
        "kind": kind,
        "non_null": int((~missing).sum()),
        "missing": int(missing.sum()),
        "missing_percent": round(float(missing.mean() * 100), 2) if len(series) else 0,
        "unique": unique_count,
        "identifier_like": identifier,
        "sample_values": [_display_value(value) for value in valid.drop_duplicates().head(3).tolist()],
        "inconsistent_types": [],
        "possible_values": [],
    }
    if kind == "numerical":
        numeric = pd.to_numeric(valid, errors="coerce").to_numpy(dtype="float64", na_value=np.nan)
        finite = numeric[np.isfinite(numeric)]
        if len(finite):
            numeric_series = pd.Series(finite)
            modes = numeric_series.mode().head(3).tolist()
            info["possible_values"] = [_display_value(value) for value in numeric_series.value_counts().head(10).index.tolist()]
            info["statistics"] = {
                "mean": float(numeric_series.mean()),
                "median": float(numeric_series.median()),
                "mode": [_display_value(value) for value in modes],
                "minimum": float(numeric_series.min()),
                "maximum": float(numeric_series.max()),
                "standard_deviation": float(numeric_series.std()) if len(finite) > 1 else None,
                "percentile_25": float(numeric_series.quantile(0.25)),
                "percentile_50": float(numeric_series.quantile(0.50)),
                "percentile_75": float(numeric_series.quantile(0.75)),
            }
            info["infinite_values"] = int(np.isinf(numeric).sum())
        else:
            info["statistics"] = {key: None for key in ("mean", "median", "minimum", "maximum", "standard_deviation", "percentile_25", "percentile_50", "percentile_75")}
            info["statistics"]["mode"] = []
            info["infinite_values"] = int(np.isinf(numeric).sum())
    else:
        counts = valid.value_counts(dropna=True).head(20)
        info["possible_values"] = [_display_value(value) for value in counts.head(10).index.tolist()]
        info["statistics"] = {
            "unique_categories": unique_count,
            "most_frequent": _display_value(counts.index[0]) if not counts.empty else None,
            "most_frequent_count": int(counts.iloc[0]) if not counts.empty else 0,
            "category_distribution": [
                {"value": _display_value(value), "count": int(count)}
                for value, count in counts.items()
            ],
        }
        if pd.api.types.is_object_dtype(series.dtype):
            type_names = sorted({type(value).__name__ for value in valid.head(500).tolist()})
            info["inconsistent_types"] = type_names if len(type_names) > 1 else []
    return info


def _target_candidates(columns, row_count):
    candidates = []
    for column in columns:
        if column["identifier_like"] or column["unique"] < 2 or column["kind"] in {"date", "other"}:
            continue
        name_tokens = _name_tokens(column["name"])
        strong_classification_name = bool(name_tokens & STRONG_CLASSIFICATION_WORDS)
        weak_classification_name = bool(name_tokens & WEAK_CLASSIFICATION_WORDS)
        regression_name = bool(name_tokens & REGRESSION_WORDS)
        unique = column["unique"]
        non_null = max(column["non_null"], 1)
        unique_ratio = unique / non_null
        kind = column["kind"]

        task = None
        score = 0.0
        reason = ""
        if kind == "categorical":
            if unique <= min(50, max(10, int(row_count * 0.2))) and unique_ratio <= 0.5:
                task = "classification"
                score = 0.62 + (0.35 if strong_classification_name else 0.14 if weak_classification_name else 0)
                reason = f"{column['name']} contains {unique} observed categories, which can represent class labels."
        elif kind == "numerical":
            if strong_classification_name and unique <= min(30, max(10, int(row_count * 0.25))):
                task = "classification"
                score = 0.97
                reason = f"{column['name']} has a classification-related name and a limited set of {unique} numeric labels."
            elif unique <= 15 and unique_ratio <= 0.25 and not regression_name:
                task = "classification"
                score = 0.62 + (0.14 if weak_classification_name else 0)
                reason = f"{column['name']} has only {unique} distinct numeric values, so it may represent classes rather than a continuous outcome."
            elif unique >= max(10, int(row_count * 0.1)) and unique_ratio >= 0.1:
                task = "regression"
                score = 0.62 + (0.2 if regression_name else 0)
                reason = f"{column['name']} is numerical with {unique} distinct values, which is more consistent with a continuous outcome."
                if regression_name:
                    reason += " Its name also suggests a measurable quantity."

        if task:
            candidates.append({
                "task_type": task,
                "target_index": column["index"],
                "target_name": column["name"],
                "score": round(min(score, 0.97), 2),
                "reason": reason,
            })
    return sorted(candidates, key=lambda candidate: candidate["score"], reverse=True)


def suggest_task(columns, row_count):
    candidates = _target_candidates(columns, row_count)
    if not candidates:
        return {
            "task_type": "clustering",
            "target_index": None,
            "target_name": None,
            "reason": "No reliable target column was identified. Clustering can group rows by their input features without a predefined output.",
            "alternatives": [],
            "candidate_targets": [],
        }

    top = candidates[0]
    near_tie = any(top["score"] - item["score"] <= 0.05 for item in candidates[1:])
    ambiguous = top["score"] < 0.72 or near_tie
    alternatives = [item for item in candidates[1:4] if item["score"] >= top["score"] - 0.2]
    candidate_targets = candidates[:5]
    if ambiguous:
        reason = ("Several columns have patterns that could represent a target, or the strongest candidate is uncertain. "
                  "Review the alternatives or choose a target manually; clustering is another option when no target is defined.")
        return {
            "task_type": "clustering",
            "target_index": None,
            "target_name": None,
            "reason": reason,
            "alternatives": alternatives or candidates[:3],
            "candidate_targets": candidate_targets,
        }
    return {
        "task_type": top["task_type"],
        "target_index": top["target_index"],
        "target_name": top["target_name"],
        "reason": top["reason"],
        "alternatives": alternatives,
        "candidate_targets": candidate_targets,
    }


def _feature_options(columns, target_index):
    available = [column for column in columns
                 if column["kind"] in SUPPORTED_FEATURE_KINDS
                 and column["non_null"] > 0
                 and column["unique"] > 1]
    suitable = [column for column in available
                if not column["identifier_like"] and column["index"] != target_index]
    suitable.sort(key=lambda column: (column["missing_percent"], -min(column["unique"], 100)))
    selected = suitable[:5]
    return {
        "options": [{"index": column["index"], "name": column["name"], "identifier_like": column["identifier_like"]} for column in available],
        "suggested": [
            {"index": column["index"], "name": column["name"],
             "reason": "Usable numeric or categorical feature with observed variation; identifier-like columns were excluded."}
            for column in selected
        ],
        "message": "Suggested from columns with observed variation and supported numeric/categorical types; identifier-like fields are excluded.",
    }


def _recommendations(task):
    descriptions = {
        "regression": [
            {"name": "Random Forest Regressor", "purpose": "Combines many decision trees to model non-linear numeric outcomes."},
            {"name": "Decision Tree Regressor", "purpose": "Models numeric outcomes with a sequence of interpretable feature splits."},
        ],
        "classification": [
            {"name": "Logistic Regression", "purpose": "Estimates class probabilities using a linear decision boundary."},
            {"name": "Random Forest Classifier", "purpose": "Combines decision trees to classify records from multiple patterns."},
        ],
        "clustering": [
            {"name": "K-Means", "purpose": "Groups records into clusters based on feature similarity."},
        ],
    }
    return descriptions[task]


def _quality_summary(dataframe, columns, stats):
    observations = []
    if stats["total_missing"]:
        observations.append(f"{stats['total_missing']:,} missing or whitespace-only cell(s) were found across {stats['columns_with_missing']} column(s). No values were changed.")
    high_missing = [column for column in columns if column["missing_percent"] >= 50]
    if high_missing:
        observations.append("High missingness (at least 50%) appears in: " + ", ".join(column["name"] for column in high_missing[:8]) + ("…" if len(high_missing) > 8 else "."))
    duplicates = stats["removable_duplicates"]
    if duplicates:
        observations.append(f"{duplicates:,} repeated row(s) could be removed by keeping the first copy. This analysis did not remove them.")
    ids = [column["name"] for column in columns if column["identifier_like"]]
    if ids:
        observations.append("Potential identifier column(s) were excluded from automatic target and feature suggestions: " + ", ".join(ids[:8]) + ("…" if len(ids) > 8 else "."))
    low_variation = [column["name"] for column in columns if 1 <= column["unique"] <= 5 and column["non_null"]]
    if low_variation:
        observations.append("Column(s) with very few observed values may be flags, small categories, or constants; check that they fit the analysis goal: " + ", ".join(low_variation[:8]) + ("…" if len(low_variation) > 8 else "."))
    inconsistent = [column["name"] for column in columns if column["inconsistent_types"]]
    if inconsistent:
        observations.append("Mixed Python value types were observed in: " + ", ".join(inconsistent[:8]) + ("…" if len(inconsistent) > 8 else "."))
    infinite = [column for column in columns if column.get("infinite_values", 0)]
    if infinite:
        observations.append("Infinite numeric values were found in: " + ", ".join(column["name"] for column in infinite[:8]) + ("…" if len(infinite) > 8 else ".") + " They are not counted as missing values.")
    if not observations:
        observations.append("No missing values, repeated rows, constant columns, or obvious identifier fields were detected by these checks.")
    return observations


def _example_data(dataframe, columns, feature_suggestions, task):
    selected = [item["index"] for item in feature_suggestions["suggested"]]
    selected += [task["target_index"]] if task["target_index"] is not None else []
    if not len(dataframe):
        row_index = None
    elif selected:
        scores = []
        for row_index_candidate in range(len(dataframe)):
            score = 0
            for index in selected:
                value = dataframe.iloc[row_index_candidate, index]
                if not pd.isna(value) and not _cell_is_blank(value):
                    score += 1
            scores.append(score)
        row_index = int(np.argmax(scores))
    else:
        row_index = 0
    record = []
    if row_index is not None:
        record = [json_value(value) for value in dataframe.iloc[row_index].tolist()]

    target_index = task["target_index"]
    possible_classes = []
    output_type = "Generated cluster/group ID (no clustering model is run here)."
    if target_index is not None:
        target_column = columns[target_index]
        target_series = dataframe.iloc[:, target_index]
        target_valid = target_series.loc[~_missing_mask(target_series)]
        if task["task_type"] == "classification":
            output_type = "Class/category from the dataset; this is an observed example, not a prediction."
            possible_classes = [_display_value(value) for value in target_valid.value_counts().head(10).index.tolist()]
        else:
            output_type = "Numerical value from the dataset; this is an observed example, not a prediction."
    else:
        target_column = None
    return {
        "record": record,
        "target_index": target_index,
        "target_name": target_column["name"] if target_index is not None else None,
        "target_type": output_type,
        "possible_classes": possible_classes,
        "note": "Illustration from one uploaded dataset row. No prediction or model training is performed.",
    }


def build_analysis(dataframe, file_size_bytes):
    columns = [_column_analysis(dataframe, index) for index in range(dataframe.shape[1])]
    cells = int(dataframe.shape[0] * dataframe.shape[1])
    total_missing = sum(column["missing"] for column in columns)
    numerical_count = sum(column["kind"] == "numerical" for column in columns)
    categorical_count = sum(column["kind"] == "categorical" for column in columns)
    duplicates = duplicate_stats(dataframe)
    stats = {
        "total_rows": int(dataframe.shape[0]),
        "total_columns": int(dataframe.shape[1]),
        "file_size_bytes": int(file_size_bytes),
        "file_size": _format_bytes(file_size_bytes),
        "numerical_columns": numerical_count,
        "categorical_columns": categorical_count,
        "total_missing": int(total_missing),
        "columns_with_missing": sum(column["missing"] > 0 for column in columns),
        "completeness_percent": round((cells - total_missing) / cells * 100, 2) if cells else 100.0,
        "duplicate_group_rows": duplicates["duplicate_rows"],
        "unique_rows": duplicates["unique_rows"],
        "removable_duplicates": duplicates["removable_duplicates"],
        "duplicate_percent": round(duplicates["removable_duplicates"] / len(dataframe) * 100, 2) if len(dataframe) else 0.0,
    }
    task = suggest_task(columns, len(dataframe))
    features = _feature_options(columns, task["target_index"])
    example = _example_data(dataframe, columns, features, task)
    recommendations_by_task = {
        task_type: _recommendations(task_type)
        for task_type in ("regression", "classification", "clustering")
    }
    analysis = {
        "overview": stats,
        "columns": columns,
        "numerical_statistics": [column for column in columns if column["kind"] == "numerical"],
        "categorical_statistics": [column for column in columns if column["kind"] == "categorical"],
        "duplicate_records": duplicate_records_page(dataframe, 1),
        "missing_columns": sorted(
            [column for column in columns if column["missing"]],
            key=lambda column: column["missing"], reverse=True,
        ),
        "quality_summary": _quality_summary(dataframe, columns, {**stats, "removable_duplicates": duplicates["removable_duplicates"]}),
        "task": task,
        "feature_suggestions": features,
        "model_recommendations": _recommendations(task["task_type"]),
        "recommendations_by_task": recommendations_by_task,
        "example": example,
        "visuals": {
            "missing": missing_value_chart(dataframe, columns),
            "correlation": correlation_chart(dataframe, columns),
        },
    }
    return analysis


def _format_bytes(size):
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


def _encode_created_figure(fig):
    try:
        return encode_figure(fig)
    finally:
        plt.close(fig)


def missing_value_chart(dataframe, columns):
    present = [column for column in columns if column["missing"]]
    if not present:
        return None
    selected = sorted(present, key=lambda column: column["missing"], reverse=True)[:30]
    labels = [column["name"] for column in selected][::-1]
    values = [column["missing"] for column in selected][::-1]
    with PLOT_LOCK:
        fig, ax = plt.subplots(figsize=(max(7, min(14, 7 + len(labels) * 0.12)), max(3.5, len(labels) * 0.28)))
        try:
            ax.barh(labels, values, color="#8B7CF6")
            ax.set_xlabel("Missing or whitespace-only cells")
            ax.set_title("Missing values by column" + (" (top 30)" if len(present) > 30 else ""))
            ax.grid(axis="x", alpha=0.2)
            fig.tight_layout()
            return _encode_created_figure(fig)
        finally:
            plt.close(fig)


def correlation_chart(dataframe, columns):
    numeric = [column for column in columns if column["kind"] == "numerical" and column["unique"] > 1]
    if len(numeric) < 2:
        return None
    selected = numeric[:20]
    positions = [column["index"] for column in selected]
    numeric_frame = dataframe.iloc[:10_000, positions].apply(pd.to_numeric, errors="coerce")
    correlation = numeric_frame.corr(numeric_only=True)
    if correlation.shape[0] < 2:
        return None
    size = max(6, min(12, len(selected) * 0.48))
    with PLOT_LOCK:
        fig, ax = plt.subplots(figsize=(size, size))
        try:
            image = ax.imshow(correlation.to_numpy(), cmap="coolwarm", vmin=-1, vmax=1, aspect="auto")
            names = [str(name)[:24] for name in correlation.columns]
            ax.set_xticks(range(len(names)), names, rotation=45, ha="right")
            ax.set_yticks(range(len(names)), names)
            ax.set_title("Correlation heatmap" + (" (first 20 suitable numeric columns)" if len(numeric) > 20 else ""))
            fig.colorbar(image, ax=ax, label="Correlation")
            fig.tight_layout()
            return _encode_created_figure(fig)
        finally:
            plt.close(fig)


def selected_column_chart(dataframe, column_index, chart_type):
    if column_index < 0 or column_index >= dataframe.shape[1]:
        raise ValueError("Choose a valid column for the chart.")
    series = dataframe.iloc[:, column_index]
    name = str(dataframe.columns[column_index])
    kind = _column_kind(series)
    if chart_type in {"histogram", "boxplot"} and kind != "numerical":
        raise ValueError("Histograms and box plots require a numerical column.")
    if chart_type == "bar" and kind not in {"categorical", "date", "other"}:
        raise ValueError("Bar charts require a categorical column.")
    if chart_type not in {"histogram", "boxplot", "bar", "distribution"}:
        raise ValueError("Choose a supported chart type.")

    if kind == "numerical":
        numeric = pd.to_numeric(series, errors="coerce").to_numpy(dtype="float64", na_value=np.nan)
        values = numeric[np.isfinite(numeric)]
        if not len(values):
            return None
        effective_type = "boxplot" if chart_type == "boxplot" else "histogram"
        with PLOT_LOCK:
            fig, ax = plt.subplots(figsize=(8, 4.5))
            try:
                if effective_type == "boxplot":
                    ax.boxplot(values, vert=False)
                    ax.set_yticks([1], [name])
                    ax.set_xlabel(name)
                    ax.set_title(f"Box plot: {name}")
                else:
                    ax.hist(values, bins="auto", color="#8B7CF6", edgecolor="white")
                    ax.set_xlabel(name)
                    ax.set_ylabel("Rows")
                    ax.set_title(f"Distribution: {name}")
                ax.grid(axis="x" if effective_type == "boxplot" else "y", alpha=0.2)
                fig.tight_layout()
                return _encode_created_figure(fig)
            finally:
                plt.close(fig)

    valid = series.loc[~_missing_mask(series)]
    counts = valid.value_counts().head(20)
    if counts.empty:
        return None
    labels = [str(value)[:40] for value in counts.index.tolist()][::-1]
    values = counts.to_numpy()[::-1]
    with PLOT_LOCK:
        fig, ax = plt.subplots(figsize=(8, max(4, len(labels) * 0.28)))
        try:
            ax.barh(labels, values, color="#35C6B0")
            ax.set_xlabel("Rows")
            ax.set_title(f"Category distribution: {name}" + (" (top 20)" if valid.nunique() > 20 else ""))
            ax.grid(axis="x", alpha=0.2)
            fig.tight_layout()
            return _encode_created_figure(fig)
        finally:
            plt.close(fig)
