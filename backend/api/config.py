"""Settings for the API. Paths are resolved from this file, so the API works
from any working directory."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = ROOT / "data" / "processed"
OUTPUTS_DIR = ROOT / "outputs"

# Origins allowed to call the API from a browser (the React dev server).
# Override with a comma-separated list: SATIM_CORS_ORIGINS="http://localhost:3000"
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "SATIM_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]

DEFAULT_PAGE_SIZE = 100
MAX_PAGE_SIZE = 1000
