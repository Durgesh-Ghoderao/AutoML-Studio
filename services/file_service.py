import base64
import mimetypes
import os
import secrets
import shutil
from datetime import datetime
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pandas as pd
from flask import session
from werkzeug.utils import secure_filename

from services.dataset_service import load_dataframe_from_path
from utils.matplotlib_backend import PLOT_LOCK, plt
from utils.config import (CLEAN_MAX_UPLOAD_BYTES, CLEAN_WORKSPACES_DIR,
                          CLEAN_WORKSPACE_TTL_SECONDS, UPLOAD_DIR)


def is_allowed_file(filename):
    from utils.config import ALLOWED_EXTENSIONS
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def load_dataframe_from_request(request):
    file = request.files.get("dataset_file")
    if file and file.filename:
        safe_name = secure_filename(file.filename)
        if not safe_name:
            raise ValueError("Invalid file name.")
        if not is_allowed_file(safe_name):
            raise ValueError("Invalid file type. Please upload CSV or Excel files.")
        file_path = UPLOAD_DIR / safe_name
        file.save(file_path)
    else:
        filename = request.form.get("filename")
        if filename is None and request.is_json:
            filename = (request.get_json(silent=True) or {}).get("filename")
        if not filename:
            raise ValueError("No dataset file provided.")
        safe_name = secure_filename(filename)
        if not safe_name:
            raise ValueError("Invalid file name.")
        file_path = UPLOAD_DIR / safe_name
        if not file_path.exists():
            raise ValueError("Dataset file not found. Upload the file first.")
    return load_dataframe_from_path(file_path), file_path


def save_prediction_output(output_df):
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
    output_filename = f"automl_predictions_{timestamp}.xlsx"
    output_df.to_excel(UPLOAD_DIR / output_filename, index=False, engine="openpyxl")
    return output_filename


def encode_figure(fig):
    graph_buffer = BytesIO()
    try:
        with PLOT_LOCK:
            fig.savefig(graph_buffer, format="png", bbox_inches="tight")
            return base64.b64encode(graph_buffer.getvalue()).decode("utf-8")
    finally:
        with PLOT_LOCK:
            plt.close(fig)
        graph_buffer.close()


def clean_workspace(create=False):
    workspace_id = session.get("clean_workspace_id")
    if not workspace_id and create:
        workspace_id = secrets.token_hex(32)
        session["clean_workspace_id"] = workspace_id
    if not workspace_id or len(workspace_id) != 64 or any(c not in "0123456789abcdef" for c in workspace_id):
        return None
    workspace = CLEAN_WORKSPACES_DIR / workspace_id
    if workspace.parent != CLEAN_WORKSPACES_DIR or workspace.is_symlink():
        return None
    if create:
        workspace.mkdir(parents=True, exist_ok=True)
    if workspace.exists():
        os.utime(workspace, None)
    return workspace


def cleanup_stale_clean_workspaces():
    now = datetime.now().timestamp()
    for workspace in CLEAN_WORKSPACES_DIR.iterdir():
        try:
            if (not workspace.is_symlink() and workspace.is_dir()
                    and workspace.parent == CLEAN_WORKSPACES_DIR
                    and now - workspace.stat().st_mtime > CLEAN_WORKSPACE_TTL_SECONDS):
                shutil.rmtree(workspace)
        except (FileNotFoundError, OSError):
            continue


def clean_dataset_dir(dataset_id, create=False):
    try:
        safe_id = UUID(str(dataset_id)).hex
    except (ValueError, TypeError, AttributeError):
        return None
    workspace = clean_workspace(create=create)
    if workspace is None:
        return None
    dataset_dir = workspace / safe_id
    if dataset_dir.parent != workspace or dataset_dir.is_symlink():
        return None
    if create:
        dataset_dir.mkdir(parents=True, exist_ok=True)
    return dataset_dir if dataset_dir.is_dir() else None


def load_clean_original(dataset_dir):
    original_path = dataset_dir / "original.pkl"
    if not original_path.is_file() or original_path.parent != dataset_dir:
        return None
    try:
        return pd.read_pickle(original_path)
    except Exception:
        return None


def prepare_download(filename):
    safe_name = secure_filename(filename)
    if not safe_name:
        return None, "Invalid file name."
    path = UPLOAD_DIR / safe_name
    if not path.is_file():
        return None, "Output file not found."
    return (UPLOAD_DIR, safe_name, mimetypes.guess_type(safe_name)[0] or "application/octet-stream"), None
