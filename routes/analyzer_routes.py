import json
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from flask import Blueprint, jsonify, request
from werkzeug.utils import secure_filename

from services.analyzer_service import build_analysis, selected_column_chart
from services.dataset_service import _read_clean_upload
from services.file_service import (clean_dataset_dir, cleanup_stale_clean_workspaces,
                                   load_clean_original)
from utils.config import (ALLOWED_EXTENSIONS, CLEAN_MAX_COLUMNS, CLEAN_MAX_ROWS,
                          CLEAN_MAX_UPLOAD_BYTES, CLEAN_WORKSPACES_DIR)

bp = Blueprint("analyzer", __name__)


@bp.route("/analyzer/analyze", methods=["POST"])
def analyze_dataset():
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

    try:
        analysis = build_analysis(dataframe, len(raw_bytes))
    except Exception:
        return jsonify({"error": "Dataset analysis failed. Check the file contents and try again."}), 400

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
        return jsonify({"error": "Could not store this dataset safely for analysis."}), 500

    return jsonify({
        "dataset_id": dataset_id,
        "filename": safe_name,
        "analysis": analysis,
    }), 200


@bp.route("/analyzer/chart/<dataset_id>", methods=["GET"])
def analyzer_chart(dataset_id):
    dataset_dir = clean_dataset_dir(dataset_id)
    dataframe = load_clean_original(dataset_dir) if dataset_dir else None
    if dataframe is None:
        return jsonify({"error": "Dataset not found in this session. Upload it again to continue."}), 404
    try:
        column_index = int(request.args.get("column", "-1"))
        chart = selected_column_chart(dataframe, column_index, request.args.get("kind", "distribution"))
    except (TypeError, ValueError) as error:
        return jsonify({"error": str(error) or "Choose a valid column and chart type."}), 400
    except Exception:
        return jsonify({"error": "Could not create a chart for this column."}), 400
    if chart is None:
        return jsonify({"error": "There are no usable values to chart for this column."}), 400
    return jsonify({"chart": chart}), 200


@bp.route("/analyzer/dataset/<dataset_id>", methods=["DELETE"])
def delete_analyzer_dataset(dataset_id):
    dataset_dir = clean_dataset_dir(dataset_id)
    if dataset_dir is None:
        return jsonify({"error": "Dataset not found in this session."}), 404
    if dataset_dir.parent.parent != CLEAN_WORKSPACES_DIR:
        return jsonify({"error": "Dataset workspace is invalid."}), 400
    shutil.rmtree(dataset_dir)
    return jsonify({"deleted": True}), 200
