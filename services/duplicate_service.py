import math

import pandas as pd

from utils.helpers import json_value

PREVIEW_LIMIT = 50
TABLE_PAGE_SIZE = 50


def duplicate_stats(dataframe):
    removable = int(dataframe.duplicated(keep="first").sum())
    duplicate_group_rows = int(dataframe.duplicated(keep=False).sum())
    total_rows = int(len(dataframe))
    return {
        "total_rows": total_rows,
        "total_columns": int(dataframe.shape[1]),
        "duplicate_rows": duplicate_group_rows,
        "unique_rows": total_rows - removable,
        "removable_duplicates": removable,
        "removable_percentage": round((removable / total_rows * 100), 2) if total_rows else 0,
    }


def duplicate_records_page(dataframe, page=1):
    duplicated = dataframe.loc[dataframe.duplicated(keep=False)]
    total_records = int(len(duplicated))
    page_count = max(1, math.ceil(total_records / TABLE_PAGE_SIZE))
    page = min(max(int(page), 1), page_count)
    start = (page - 1) * TABLE_PAGE_SIZE
    rows = [
        [json_value(value) for value in row]
        for row in duplicated.iloc[start:start + TABLE_PAGE_SIZE].itertuples(index=False, name=None)
    ]
    return {
        "columns": [str(column) for column in dataframe.columns],
        "rows": rows,
        "total_records": total_records,
        "page": page,
        "page_size": TABLE_PAGE_SIZE,
        "page_count": page_count,
    }


def remove_duplicates(dataframe):
    cleaned = dataframe.drop_duplicates(keep="first").copy()
    removed = int(len(dataframe) - len(cleaned))
    preview = [
        [json_value(value) for value in row]
        for row in cleaned.head(PREVIEW_LIMIT).itertuples(index=False, name=None)
    ]
    return cleaned, {
        "rows_removed": removed,
        "stats": duplicate_stats(cleaned),
        "preview_limit": PREVIEW_LIMIT,
        "preview": preview,
        "columns": [str(column) for column in cleaned.columns],
    }
