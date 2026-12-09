from flask import Blueprint, jsonify, request
from services.file_service import load_dataframe_from_request
from services.prediction_service import train_prediction
from utils.helpers import parse_input_columns

bp = Blueprint("prediction", __name__)

@bp.route("/train", methods=["POST"])
def train_model():
    try:
        payload = request.get_json(silent=True) or {}
        form_data = request.form

        problem_type = (form_data.get("problem_type") or payload.get("problem_type") or "").strip().lower()
        explanation_mode = (form_data.get("explanation_mode") or payload.get("explanation_mode") or "").strip().lower()
        target_col = (form_data.get("target_col") or payload.get("target_col") or "").strip()
        raw_input_cols = form_data.get("input_cols") if form_data.get("input_cols") is not None else payload.get("input_cols")
        input_cols = parse_input_columns(raw_input_cols)

        if explanation_mode not in {"non-technical", "technical"}:
            return jsonify({"error": "Invalid or missing explanation_mode. Choose non-technical or technical."}), 400

        if problem_type == "clustering":
            # Target is kept in UI, but clustering ignores it by design.
            target_col = ""

        if problem_type not in {"regression", "classification", "clustering"}:
            return jsonify({"error": "Invalid problem_type. Use regression, classification, or clustering."}), 400

        if not input_cols:
            return jsonify({"error": "Input columns are required."}), 400

        if problem_type in {"regression", "classification"} and not target_col:
            return jsonify({"error": "Target column is required for regression/classification."}), 400

        df, _file_path = load_dataframe_from_request(request)

        missing_cols = [col for col in input_cols if col not in df.columns]
        if missing_cols:
            return jsonify({"error": f"Columns not found: {missing_cols}"}), 400

        result = train_prediction(df, problem_type, input_cols, target_col, explanation_mode)
        return jsonify(result), 200
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except Exception as error:
        return jsonify({"error": f"Training failed: {str(error)}"}), 500
