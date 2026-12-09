import mimetypes
from flask import Blueprint, jsonify, request, send_from_directory
from werkzeug.utils import secure_filename
from utils.config import UPLOAD_DIR
from services.file_service import is_allowed_file
from services.dataset_service import load_dataframe_from_path, read_csv_with_fallback

bp = Blueprint("uploads", __name__)

@bp.route("/upload-columns", methods=["POST"])
def upload_columns():
    file = request.files.get("dataset_file")
    if file is None or file.filename == "":
        return jsonify({"error": "No file provided."}), 400

    if not is_allowed_file(file.filename):
        return jsonify({"error": "Invalid file type. Please upload CSV or Excel files."}), 400

    safe_name = secure_filename(file.filename)
    if not safe_name:
        return jsonify({"error": "Invalid file name."}), 400

    file_path = UPLOAD_DIR / safe_name

    try:
        file.save(file_path)
        extension = file_path.suffix.lower()
        print("Received file:", safe_name)
        print("File extension:", extension)

        if extension == ".csv":
            dataframe = read_csv_with_fallback(file_path)
        else:
            dataframe = load_dataframe_from_path(file_path)

        columns = dataframe.columns.tolist()
        return jsonify({"columns": columns}), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception:
        return jsonify(
            {
                "error": "Unable to read columns from the uploaded file. Please check file format and contents."
            }
        ), 400


@bp.route("/download/<filename>", methods=["GET"])
def download_file(filename):
    safe_name = secure_filename(filename)
    if not safe_name:
        return jsonify({"error": "Invalid file name."}), 400
    path = UPLOAD_DIR / safe_name
    if not path.is_file():
        return jsonify({"error": "Output file not found."}), 404
    mimetype = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    return send_from_directory(
        UPLOAD_DIR,
        safe_name,
        mimetype=mimetype,
        as_attachment=True,
        download_name=safe_name,
    )
