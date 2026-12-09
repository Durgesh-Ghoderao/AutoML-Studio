import hashlib
import os
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
CLEAN_TEMP_BASE = Path(tempfile.gettempdir()).resolve()
if os.name == "nt" and not str(CLEAN_TEMP_BASE).startswith("\\\\?\\"):
    CLEAN_TEMP_BASE = Path("\\\\?\\" + str(CLEAN_TEMP_BASE))
CLEAN_WORKSPACES_DIR = CLEAN_TEMP_BASE / (
    "smartml-clean-" + hashlib.sha256(str(BASE_DIR).encode("utf-8")).hexdigest()[:16]
)
CLEAN_WORKSPACES_DIR.mkdir(exist_ok=True)
CLEAN_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
CLEAN_MAX_UNPACKED_BYTES = 100 * 1024 * 1024
CLEAN_MAX_ROWS = 250_000
CLEAN_MAX_COLUMNS = 500
CLEAN_WORKSPACE_TTL_SECONDS = 24 * 60 * 60
ALLOWED_EXTENSIONS = {".csv", ".xls", ".xlsx"}
