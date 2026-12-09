import re
import zipfile
from datetime import datetime
from io import BytesIO

import numpy as np
import pandas as pd

from utils.config import CLEAN_MAX_UNPACKED_BYTES
from utils.helpers import json_value


CSV_ENCODINGS = ("utf-8", "utf-8-sig", "cp1252", "latin1")


def read_csv_with_fallback(source, **kwargs):
    """Read a CSV using strict decoding and a small set of common encodings."""
    last_decode_error = None
    for encoding in CSV_ENCODINGS:
        if hasattr(source, "seek"):
            source.seek(0)
        try:
            return pd.read_csv(source, encoding=encoding, **kwargs)
        except UnicodeDecodeError as error:
            last_decode_error = error
        except pd.errors.EmptyDataError as error:
            raise ValueError("The CSV file is empty or contains no readable columns.") from error
        except pd.errors.ParserError as error:
            raise ValueError("The CSV structure is invalid. Check its delimiters and quoted values.") from error

    raise ValueError(
        "The CSV text could not be decoded. Save the file as UTF-8 or Windows-1252 and try again."
    ) from last_decode_error


def load_dataframe_from_path(file_path):
    if str(file_path).lower().endswith(".csv"):
        return read_csv_with_fallback(file_path)
    return pd.read_excel(file_path, engine="openpyxl", sheet_name=0)


def _read_clean_upload(raw_bytes, extension):
    if extension == ".csv":
        dataframe = read_csv_with_fallback(BytesIO(raw_bytes), dtype=object)
        for column in dataframe.columns:
            values = dataframe[column].dropna()
            text_values = values.astype(str)
            normalized_name = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(column)).lower().replace("_", " ").replace("-", " ")
            id_like = any(token in normalized_name.split() for token in
                          ("id", "identifier", "code", "zipcode", "postal", "phone"))
            leading_zero = text_values.str.match(r"^[+-]?0\d+").any()
            converted = pd.to_numeric(text_values, errors="coerce")
            if not id_like and not leading_zero and not values.empty and converted.notna().all():
                dataframe[column] = pd.to_numeric(dataframe[column], errors="coerce")
        return dataframe
    if extension == ".xlsx":
        try:
            with zipfile.ZipFile(BytesIO(raw_bytes)) as workbook:
                if sum(item.file_size for item in workbook.infolist()) > CLEAN_MAX_UNPACKED_BYTES:
                    raise ValueError("The uncompressed Excel workbook exceeds the 100 MB limit.")
        except zipfile.BadZipFile as error:
            raise ValueError("This is not a valid .xlsx workbook.") from error
        return pd.read_excel(BytesIO(raw_bytes), engine="openpyxl", sheet_name=0, dtype=object)
    if extension == ".xls":
        try:
            return pd.read_excel(BytesIO(raw_bytes), engine="xlrd", sheet_name=0, dtype=object)
        except ImportError as error:
            raise ValueError("Legacy .xls files need the xlrd package. Install xlrd to enable this format.") from error
    raise ValueError("Unsupported file type. Upload a CSV, XLS, or XLSX file.")


def _cell_is_blank(value):
    return isinstance(value, str) and value.strip() == ""


def _column_data(df, index):
    series = df.iloc[:, index]
    name = str(df.columns[index])
    blank_mask = series.map(_cell_is_blank)
    missing_mask = series.isna() | blank_mask
    missing_count = int(missing_mask.sum())
    dtype = str(series.dtype)
    numeric = (pd.api.types.is_numeric_dtype(series.dtype)
               and not pd.api.types.is_bool_dtype(series.dtype))
    infinite_count = 0
    finite_count = 0
    if numeric:
        values = pd.to_numeric(series, errors="coerce").to_numpy(dtype="float64", na_value=np.nan)
        infinite_count = int(np.isinf(values).sum())
        finite_count = int(np.isfinite(values).sum())

    nonmissing = series[~missing_mask]
    trim_candidate_count = int(series.map(
        lambda value: isinstance(value, str) and value != value.strip()
    ).sum())
    observed_types = sorted({type(value).__name__ for value in nonmissing.tolist()})
    normalized_name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower().replace("_", " ").replace("-", " ")
    id_like = any(token in normalized_name.split() for token in
                  ("id", "identifier", "code", "zipcode", "postal", "phone"))
    numeric_suggestion = False
    if not numeric and not id_like and not nonmissing.empty:
        text_values = nonmissing.astype(str)
        leading_zero = text_values.str.match(r"^[+-]?0\d+").any()
        converted = pd.to_numeric(text_values, errors="coerce")
        numeric_suggestion = bool(converted.notna().all() and not leading_zero)

    inconsistent = len(observed_types) > 1 or numeric_suggestion
    if numeric:
        column_kind = "Numerical"
        suggestion = "Review missing values; mean or median can be used."
    elif numeric_suggestion:
        column_kind = "Categorical (numeric text)"
        suggestion = "Values look numeric; review the optional numeric conversion."
    else:
        column_kind = "Categorical"
        suggestion = "Review missing values; mode or a custom value can be used."
    if missing_count == len(df) and len(df):
        suggestion = "All values are missing or blank; use a custom value or remove affected rows."
    if infinite_count:
        suggestion += f" {infinite_count} infinite value(s) detected."

    return {
        "name": name,
        "dtype": dtype,
        "kind": column_kind,
        "missing_count": missing_count,
        "null_count": int(series.isna().sum()),
        "missing_percent": round((missing_count / len(df) * 100), 2) if len(df) else 0,
        "blank_count": int(blank_mask.sum()),
        "trim_candidate_count": trim_candidate_count,
        "infinite_count": infinite_count,
        "finite_count": finite_count,
        "inconsistent": inconsistent,
        "observed_types": observed_types,
        "suggested_conversion": "numeric" if numeric_suggestion else None,
        "suggestion": suggestion,
    }


def _clean_stats(df):
    columns = [_column_data(df, index) for index in range(df.shape[1])]
    total_missing = sum(item["missing_count"] for item in columns)
    columns_missing = sum(item["missing_count"] > 0 for item in columns)
    return {
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "total_missing_cells": int(total_missing),
        "columns_with_missing": int(columns_missing),
        "blank_cells": int(sum(item["blank_count"] for item in columns)),
        "infinite_values": int(sum(item["infinite_count"] for item in columns)),
        "column_analysis": columns,
    }


def _clean_preview(df, limit=50):
    return [[json_value(value) for value in row]
            for row in df.head(limit).itertuples(index=False, name=None)]
