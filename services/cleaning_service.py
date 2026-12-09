import numpy as np
import pandas as pd

from services.dataset_service import _cell_is_blank, _clean_stats

def _count_changed_cells(before, after):
    common = before.loc[after.index]
    changed = 0
    for column in before.columns:
        for old, new in zip(common[column].tolist(), after[column].tolist()):
            old_missing = bool(pd.isna(old))
            new_missing = bool(pd.isna(new))
            if old_missing != new_missing:
                changed += 1
            elif not old_missing and type(old) is not type(new):
                changed += 1
            elif not old_missing:
                try:
                    changed += int(bool(old != new))
                except (TypeError, ValueError):
                    changed += int(repr(old) != repr(new))
    return changed


def _apply_cleaning(original, options):
    if not isinstance(options, dict):
        raise ValueError("Cleaning options must be provided as an object.")
    cleaned = original.copy(deep=True)
    original_rows = len(cleaned)
    operations = []
    trim_whitespace = options.get("trim_whitespace", False)
    treat_blanks = options.get("treat_blanks_as_missing", False)
    replace_infinity = options.get("replace_infinity", False)
    if not all(isinstance(flag, bool) for flag in (trim_whitespace, treat_blanks, replace_infinity)):
        raise ValueError("Cleaning switches must be true or false.")

    if trim_whitespace:
        trimmed = 0
        for column in cleaned.columns:
            before_values = cleaned[column].copy()
            after_values = [value.strip() if isinstance(value, str) else value
                            for value in before_values.tolist()]
            column_trimmed = sum(isinstance(a, str) and a != b for a, b in
                                 zip(before_values.tolist(), after_values))
            if column_trimmed:
                cleaned[column] = pd.Series(after_values, index=cleaned.index, dtype=object)
                trimmed += column_trimmed
        if trimmed:
            operations.append(f"Removed leading/trailing whitespace from {trimmed} cell(s).")

    if treat_blanks:
        blank_count = 0
        for column in cleaned.columns:
            blank_mask = cleaned[column].map(_cell_is_blank)
            blank_count += int(blank_mask.sum())
            if blank_mask.any():
                cleaned.loc[blank_mask, column] = np.nan
        operations.append(f"Treated {blank_count} whitespace-only cell(s) as missing.")

    conversions = options.get("conversions", {})
    missing_actions = options.get("missing_actions", {})
    if not isinstance(conversions, dict) or not isinstance(missing_actions, dict):
        raise ValueError("Column cleaning selections are invalid.")
    column_map = {str(column): column for column in cleaned.columns}
    if len(column_map) != len(cleaned.columns):
        raise ValueError("Column names must be unique when converted to text.")
    if set(conversions) - set(column_map) or set(missing_actions) - set(column_map):
        raise ValueError("A selected column is not present in this dataset.")

    for display_name, conversion in conversions.items():
        column = column_map[display_name]
        if conversion != "numeric":
            raise ValueError(f"Unsupported conversion selected for {display_name}.")
        info = next(item for item in _clean_stats(original)["column_analysis"]
                    if item["name"] == display_name)
        if info["suggested_conversion"] != "numeric":
            raise ValueError(f"A safe numeric conversion was not suggested for {display_name}.")
        if not treat_blanks and cleaned[column].map(_cell_is_blank).any():
            raise ValueError(f"Column {display_name} contains blank text. Enable the blank-as-missing option before converting it.")
        try:
            cleaned[column] = pd.to_numeric(cleaned[column], errors="raise")
        except (TypeError, ValueError) as error:
            raise ValueError(f"Column {display_name} could not be converted safely to numeric values.") from error
        operations.append(f"Converted {display_name} to numeric values.")

    if replace_infinity:
        infinity_count = 0
        for column in cleaned.columns:
            if pd.api.types.is_numeric_dtype(cleaned[column].dtype):
                values = pd.to_numeric(cleaned[column], errors="coerce").to_numpy(dtype="float64", na_value=np.nan)
                infinite_mask = np.isinf(values)
                infinity_count += int(infinite_mask.sum())
                if infinite_mask.any():
                    cleaned.loc[infinite_mask, column] = np.nan
        operations.append(f"Replaced {infinity_count} positive/negative infinite value(s) with missing values.")

    drop_columns = []
    for display_name, selection in missing_actions.items():
        column = column_map[display_name]
        if not isinstance(selection, dict):
            raise ValueError(f"Missing-value settings for {display_name} are invalid.")
        action = selection.get("action", "leave")
        if action not in {"leave", "mean", "median", "mode", "custom", "drop"}:
            raise ValueError(f"Unsupported missing-value action for {display_name}.")
        if action in {"mean", "median"} and not pd.api.types.is_numeric_dtype(cleaned[column].dtype):
            raise ValueError(f"Mean/median imputation is only valid for numerical column {display_name}.")
        if action == "mode" and pd.api.types.is_numeric_dtype(cleaned[column].dtype):
            raise ValueError(f"Mode imputation is only offered for categorical column {display_name}.")
        missing_count = int(cleaned[column].isna().sum())
        if treat_blanks:
            missing_count = int((cleaned[column].isna() | cleaned[column].map(_cell_is_blank)).sum())
        if action == "leave" or missing_count == 0:
            continue
        if action == "drop":
            drop_columns.append(column)
            continue
        if action == "mean" or action == "median":
            finite = cleaned[column].dropna()
            finite = finite[np.isfinite(pd.to_numeric(finite, errors="coerce"))]
            if finite.empty:
                raise ValueError(f"Column {display_name} has no finite numeric values for {action} imputation.")
            fill_value = float(finite.mean() if action == "mean" else finite.median())
        elif action == "mode":
            modes = cleaned[column].dropna().mode()
            if treat_blanks:
                modes = modes[~modes.map(_cell_is_blank)]
            if modes.empty:
                raise ValueError(f"Column {display_name} has no non-missing value to use as its mode.")
            fill_value = modes.iloc[0]
        else:
            if "value" not in selection:
                raise ValueError(f"Enter a custom value for column {display_name}.")
            fill_value = selection["value"]
            if not isinstance(fill_value, (str, int, float, bool)):
                raise ValueError(f"Custom value for column {display_name} must be a single text or numeric value.")
            if pd.api.types.is_numeric_dtype(cleaned[column].dtype):
                try:
                    fill_value = pd.to_numeric(pd.Series([fill_value]), errors="raise").iloc[0]
                except (TypeError, ValueError) as error:
                    raise ValueError(f"Custom value for numerical column {display_name} must be numeric.") from error
        filled = int(cleaned[column].isna().sum())
        if treat_blanks:
            filled = int((cleaned[column].isna() | cleaned[column].map(_cell_is_blank)).sum())
        cleaned[column] = cleaned[column].fillna(fill_value)
        if treat_blanks:
            cleaned[column] = cleaned[column].map(
                lambda value: fill_value if _cell_is_blank(value) else value
            )
        operations.append(f"Filled {filled} missing cell(s) in {display_name} using {action}.")

    if drop_columns:
        rows_before = len(cleaned)
        cleaned = cleaned.dropna(subset=drop_columns)
        if treat_blanks:
            blank_rows = cleaned[drop_columns].apply(lambda column: column.map(_cell_is_blank)).any(axis=1)
            cleaned = cleaned.loc[~blank_rows]
        rows_removed = rows_before - len(cleaned)
        operations.append(f"Removed {rows_removed} row(s) with missing values in selected columns.")

    cleaned = cleaned.loc[:, original.columns]
    changed_cells = _count_changed_cells(original, cleaned)
    return cleaned, {
        "rows_removed": original_rows - len(cleaned),
        "cells_modified": changed_cells,
        "operations": operations or ["No cleaning transformations were selected."],
    }
