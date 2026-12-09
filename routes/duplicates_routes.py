import json
import shutil
import zipfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pandas as pd
from flask import Blueprint, jsonify, request, send_file
from werkzeug.utils import secure_filename

from services.dataset_service import _read_clean_upload
from services.duplicate_service import duplicate_records_page, duplicate_stats, remove_duplicates
from services.file_service import (clean_dataset_dir, cleanup_stale_clean_workspaces,
                                   load_clean_original)
from utils.config import (ALLOWED_EXTENSIONS, CLEAN_MAX_COLUMNS, CLEAN_MAX_ROWS,
                          CLEAN_MAX_UPLOAD_BYTES, CLEAN_WORKSPACES_DIR)

bp = Blueprint("duplicates", __name__)


def _dataset_metadata(dataset_dir):
    metadata_path = dataset_dir / "metadata.json"
    if not metadata_path.is_file() or metadata_path.parent != dataset_dir:
        return None
    try:
        return json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@bp.route("/duplicates/analyze", methods=["POST"])
def analyze_duplicates():
    upload = request.files.get("dataset_file")
    if upload is None or not upload.filename:
        return jsonify({"error": "Choose a CSV or Excel dataset to analyze."}), 400

    extension = Path(upload.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        return jsonify({"error": "Unsupported file type. Upload CSV, XLS, or XLSX."}), 400
    safe_name = secure_filename(upload.filename)
    if not safe_name:
        return jsonify({"error": "The uploaded filename is invalid."}), 400

    raw_bytes = upload.stream.read(CLEAN_MAX_UPLOAD_BYTES + 1)
    if len(raw_bytes) > CLEAN_MAX_UPLOAD_BYTES:
        return jsonify({"error": "The upload exceeds the 25 MB limit."}), 413
    try:
        dataframe = _read_clean_upload(raw_bytes, extension)
    except (ValueError, ImportError, zipfile.BadZipFile) as error:
        return jsonify({"error": str(error) or "Unable to read this dataset."}), 400
    except Exception:
        return jsonify({"error": "Unable to read this dataset. Check that the file is valid and not password-protected."}), 400

    if dataframe.empty or dataframe.shape[1] == 0:
        return jsonify({"error": "The dataset is empty. Include at least one data row and one column."}), 400
    if dataframe.shape[0] > CLEAN_MAX_ROWS or dataframe.shape[1] > CLEAN_MAX_COLUMNS:
        return jsonify({"error": "The dataset exceeds the supported limit of 250,000 rows or 500 columns."}), 413

    cleanup_stale_clean_workspaces()
    dataset_id = uuid4().hex
    dataset_dir = clean_dataset_dir(dataset_id, create=True)
    if dataset_dir is None:
        return jsonify({"error": "Could not create a private workspace for this dataset."}), 500
    try:
        dataframe.to_pickle(dataset_dir / "original.pkl")
        metadata = {
            "source_name": safe_name,
            "extension": extension,
            "uploaded_at": datetime.now().isoformat(),
        }
        (dataset_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    except Exception:
        shutil.rmtree(dataset_dir, ignore_errors=True)
        return jsonify({"error": "Could not store this dataset safely for duplicate analysis."}), 500

    return jsonify({
        "dataset_id": dataset_id,
        "filename": safe_name,
        "format": extension,
        "stats": duplicate_stats(dataframe),
        "duplicate_table": duplicate_records_page(dataframe, 1),
        "preview_limit": 50,
    }), 200


@bp.route("/duplicates/records/<dataset_id>", methods=["GET"])
def get_duplicate_records(dataset_id):
    dataset_dir = clean_dataset_dir(dataset_id)
    dataframe = load_clean_original(dataset_dir) if dataset_dir else None
    if dataframe is None:
        return jsonify({"error": "Dataset not found in this session. Upload it again to continue."}), 404
    try:
        page = int(request.args.get("page", "1"))
        if page < 1:
            raise ValueError
    except ValueError:
        return jsonify({"error": "Page must be a positive integer."}), 400
    return jsonify(duplicate_records_page(dataframe, page)), 200


@bp.route("/duplicates/remove", methods=["POST"])
def remove_dataset_duplicates():
    payload = request.get_json(silent=True) or {}
    dataset_id = payload.get("dataset_id")
    dataset_dir = clean_dataset_dir(dataset_id)
    dataframe = load_clean_original(dataset_dir) if dataset_dir else None
    if dataframe is None:
        return jsonify({"error": "Dataset not found in this session. Upload it again to continue."}), 404
    try:
        cleaned, result = remove_duplicates(dataframe)
        cleaned.to_pickle(dataset_dir / "cleaned.pkl")
    except Exception:
        return jsonify({"error": "Could not remove duplicate records from this dataset."}), 500
    result["dataset_id"] = dataset_id
    return jsonify(result), 200


@bp.route("/duplicates/download/<dataset_id>", methods=["GET"])
def download_deduplicated_dataset(dataset_id):
    dataset_dir = clean_dataset_dir(dataset_id)
    if dataset_dir is None:
        return jsonify({"error": "Dataset not found in this session."}), 404
    cleaned_path = dataset_dir / "cleaned.pkl"
    metadata = _dataset_metadata(dataset_dir)
    if not cleaned_path.is_file() or cleaned_path.parent != dataset_dir:
        return jsonify({"error": "Remove duplicates before downloading the cleaned dataset."}), 404
    if metadata is None or metadata.get("extension") not in ALLOWED_EXTENSIONS:
        return jsonify({"error": "Original dataset format information is unavailable."}), 404
    try:
        dataframe = pd.read_pickle(cleaned_path)
        extension = metadata["extension"]
        buffer = BytesIO()
        if extension == ".csv":
            dataframe.to_csv(buffer, index=False, encoding="utf-8-sig")
            mimetype = "text/csv; charset=utf-8"
        elif extension == ".xlsx":
            dataframe.to_excel(buffer, index=False, engine="openpyxl")
            mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            try:
                import xlwt
            except ImportError:
                return jsonify({"error": "Downloading .xls files requires the xlwt package."}), 501
            _write_xls(dataframe, buffer, xlwt)
            mimetype = "application/vnd.ms-excel"
        buffer.seek(0)
        download_name = f"cleaned_dataset{extension}"
        return send_file(buffer, mimetype=mimetype, as_attachment=True, download_name=download_name)
    except Exception:
        return jsonify({"error": "Could not prepare the cleaned dataset download."}), 500


def _write_xls(dataframe, buffer, xlwt):
    if len(dataframe) > 65_535 or dataframe.shape[1] > 256:
        raise ValueError("The cleaned dataset exceeds the .xls format limits.")
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("Cleaned Dataset")
    date_style = xlwt.easyxf(num_format_str="YYYY-MM-DD HH:MM:SS")
    for column_index, name in enumerate(dataframe.columns):
        sheet.write(0, column_index, str(name))
    for row_index, row in enumerate(dataframe.itertuples(index=False, name=None), start=1):
        for column_index, value in enumerate(row):
            if value is None or value is pd.NA:
                continue
            try:
                if pd.isna(value):
                    continue
            except (TypeError, ValueError):
                pass
            if isinstance(value, (pd.Timestamp, datetime)):
                dt_value = value.to_pydatetime() if isinstance(value, pd.Timestamp) else value
                sheet.write(row_index, column_index, xlwt.Utils.datetime_to_excel(dt_value), date_style)
            elif isinstance(value, (str, int, float, bool)):
                sheet.write(row_index, column_index, value)
            else:
                sheet.write(row_index, column_index, str(value))
    workbook.save(buffer)


@bp.route("/duplicates/dataset/<dataset_id>", methods=["DELETE"])
def delete_duplicate_dataset(dataset_id):
    dataset_dir = clean_dataset_dir(dataset_id)
    if dataset_dir is None:
        return jsonify({"error": "Dataset not found in this session."}), 404
    if dataset_dir.parent.parent != CLEAN_WORKSPACES_DIR:
        return jsonify({"error": "Dataset workspace is invalid."}), 400
    shutil.rmtree(dataset_dir)
    return jsonify({"deleted": True}), 200
