from flask import Blueprint, send_from_directory
from utils.config import BASE_DIR

bp = Blueprint("main", __name__)

@bp.route("/")
def serve_index():
    return send_from_directory(BASE_DIR, "index.html")


@bp.route("/result")
def serve_result():
    return send_from_directory(BASE_DIR, "result.html")
