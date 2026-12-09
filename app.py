import os
import secrets

from utils import matplotlib_backend  # Configure headless plotting before importing routes/models.
from flask import Flask, jsonify, request
from flask_cors import CORS

from routes.cleaning_routes import bp as cleaning_blueprint
from routes.analyzer_routes import bp as analyzer_blueprint
from routes.duplicates_routes import bp as duplicates_blueprint
from routes.main_routes import bp as main_blueprint
from routes.prediction_routes import bp as prediction_blueprint
from routes.upload_routes import bp as upload_blueprint
from utils.config import BASE_DIR, CLEAN_MAX_UPLOAD_BYTES


def create_app():
    application = Flask(__name__, static_folder=str(BASE_DIR), static_url_path="")
    application.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
    CORS(application)
    application.register_blueprint(main_blueprint)
    application.register_blueprint(upload_blueprint)
    application.register_blueprint(prediction_blueprint)
    application.register_blueprint(cleaning_blueprint)
    application.register_blueprint(duplicates_blueprint)
    application.register_blueprint(analyzer_blueprint)

    @application.before_request
    def limit_clean_upload_size():
        if request.path in {"/clean/upload", "/duplicates/analyze", "/analyzer/analyze"} and request.content_length is not None:
            if request.content_length > CLEAN_MAX_UPLOAD_BYTES + 1024 * 1024:
                return jsonify({"error": "The upload exceeds the 25 MB limit."}), 413

    return application


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(
        debug=True,
        use_reloader=False,
        threaded=True,
        host="127.0.0.1",
        port=port
    )
