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

from utils.config import (ALLOWED_EXTENSIONS, CLEAN_MAX_UPLOAD_BYTES, CLEAN_MAX_ROWS, CLEAN_MAX_COLUMNS, CLEAN_WORKSPACES_DIR)
from services.file_service import (cleanup_stale_clean_workspaces, clean_dataset_dir,
                                   load_clean_original, clean_workspace)
from services.dataset_service import _read_clean_upload, _clean_stats, _clean_preview
from services.cleaning_service import _apply_cleaning

bp = Blueprint("cleaning", __name__)

@bp.route("/clean/upload", methods=["POST"])
def clean_upload():
    upload = request.files.get("dataset_file")
    if upload is None or not upload.filename:
        return jsonify({"error": "Choose a CSV or Excel dataset to upload."}), 400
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

    if dataframe.shape[0] > CLEAN_MAX_ROWS or dataframe.shape[1] > CLEAN_MAX_COLUMNS:
        return jsonify({"error": "The dataset exceeds the supported limit of 250,000 rows or 500 columns."}), 413
    if dataframe.columns.has_duplicates or len({str(column) for column in dataframe.columns}) != dataframe.shape[1]:
        return jsonify({"error": "Duplicate column names must be resolved before cleaning."}), 400

    cleanup_stale_clean_workspaces()
    dataset_id = uuid4().hex
    dataset_dir = clean_dataset_dir(dataset_id, create=True)
    if dataset_dir is None:
        return jsonify({"error": "Could not create a private workspace for this dataset."}), 500
    try:
        dataframe.to_pickle(dataset_dir / "original.pkl")
        metadata = {"source_name": safe_name, "uploaded_at": datetime.now().isoformat()}
        (dataset_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    except Exception:
        shutil.rmtree(dataset_dir, ignore_errors=True)
        return jsonify({"error": "Could not store this dataset safely for cleaning."}), 500

    return jsonify({
        "dataset_id": dataset_id,
        "filename": safe_name,
        "stats": _clean_stats(dataframe),
        "preview_limit": 50,
        "preview": _clean_preview(dataframe),
        "columns": [str(column) for column in dataframe.columns],
    }), 200


@bp.route("/clean/apply", methods=["POST"])
def clean_apply():
    payload = request.get_json(silent=True) or {}
    dataset_dir = clean_dataset_dir(payload.get("dataset_id"))
    if dataset_dir is None:
        return jsonify({"error": "Dataset not found in this session. Upload it again to continue."}), 404
    original = load_clean_original(dataset_dir)
    if original is None:
        return jsonify({"error": "The original dataset is no longer available. Upload it again."}), 404
    try:
        cleaned, changes = _apply_cleaning(original, payload.get("options", {}))
        cleaned.to_pickle(dataset_dir / "cleaned.pkl")
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except Exception:
        return jsonify({"error": "Cleaning failed. Review the selected actions and try again."}), 400
    return jsonify({
        "dataset_id": payload["dataset_id"],
        "before": _clean_stats(original),
        "after": _clean_stats(cleaned),
        "changes": changes,
        "preview_limit": 50,
        "preview": _clean_preview(cleaned),
    }), 200


@bp.route("/clean/download/<dataset_id>/<file_format>", methods=["GET"])
def clean_download(dataset_id, file_format):
    if file_format not in {"csv", "xlsx"}:
        return jsonify({"error": "Choose csv or xlsx as the download format."}), 400
    dataset_dir = clean_dataset_dir(dataset_id)
    if dataset_dir is None:
        return jsonify({"error": "Dataset not found in this session."}), 404
    cleaned = dataset_dir / "cleaned.pkl"
    if not cleaned.is_file() or cleaned.parent != dataset_dir:
        return jsonify({"error": "Apply cleaning before downloading this dataset."}), 404
    try:
        dataframe = pd.read_pickle(cleaned)
        buffer = BytesIO()
        if file_format == "csv":
            buffer.write(dataframe.to_csv(index=False).encode("utf-8-sig"))
            mimetype = "text/csv; charset=utf-8"
            filename = "cleaned_dataset.csv"
        else:
            dataframe.to_excel(buffer, index=False, engine="openpyxl")
            mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            filename = "cleaned_dataset.xlsx"
        buffer.seek(0)
        return send_file(buffer, mimetype=mimetype, as_attachment=True, download_name=filename)
    except Exception:
        return jsonify({"error": "Could not prepare the cleaned dataset download."}), 500


@bp.route("/clean/dataset/<dataset_id>", methods=["DELETE"])
def clean_delete_dataset(dataset_id):
    dataset_dir = clean_dataset_dir(dataset_id)
    if dataset_dir is None:
        return jsonify({"error": "Dataset not found in this session."}), 404
    workspace = dataset_dir.parent
    if workspace.parent != CLEAN_WORKSPACES_DIR:
        return jsonify({"error": "Dataset workspace is invalid."}), 400
    shutil.rmtree(dataset_dir)
    return jsonify({"deleted": True}), 200
