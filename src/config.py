"""Central configuration, constants, vehicle metadata, and safe env loading."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from dotenv import dotenv_values, load_dotenv

# Base project directories
BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
ZENODO_DIR = RAW_DATA_DIR / "zenodo_13951512"
SMTA_DIR = RAW_DATA_DIR / "smta"
BACKUPS_DIR = BASE_DIR / "backups"
DB_PATH = DATA_DIR / "karachi_transit.db"
ALERTS_DEMO_CSV = DATA_DIR / "alerts_demo.csv"

# Track the last loaded .env signature (mtime_ns, size) so edits made while
# Streamlit is running are picked up automatically without overriding test mocks.
_LAST_ENV_SIGNATURE: Optional[Tuple[int, int]] = None


def _get_env_file_signature() -> Optional[Tuple[int, int]]:
    """Return (mtime_ns, size) for project-root .env, or None if missing."""
    try:
        st_info = ENV_FILE.stat()
    except OSError:
        return None
    return (st_info.st_mtime_ns, st_info.st_size)


def load_project_env(force: bool = False) -> None:
    """Load the actual project-root .env file (never .env.example)."""
    global _LAST_ENV_SIGNATURE
    sig = _get_env_file_signature()

    if sig is None:
        _LAST_ENV_SIGNATURE = None
        return

    if not force and _LAST_ENV_SIGNATURE is None:
        load_dotenv(dotenv_path=ENV_FILE, override=False)
        _LAST_ENV_SIGNATURE = sig
        return

    if force or sig != _LAST_ENV_SIGNATURE:
        values = dotenv_values(dotenv_path=ENV_FILE)
        for key in ("GEMINI_API_KEY", "GEMINI_MODEL"):
            if key in values:
                val = values[key]
                os.environ[key] = "" if val is None else str(val)
        _LAST_ENV_SIGNATURE = sig


# Load immediately before any module reads environment variables
load_project_env(force=False)

# Default Karachi map center (city center / Saddar area)
KARACHI_CENTER: Tuple[float, float] = (24.8750, 67.0650)
KARACHI_DEFAULT_ZOOM = 12

# Expanded Karachi public transport vehicle categories
VEHICLE_TYPES: List[str] = [
    "BRT",
    "People's Bus",
    "Pink Bus",
    "EV Bus",
    "Double Decker",
    "Coach",
    "Bus",
    "Minibus",
    "Chinchi",
]

VEHICLE_CSV_FILES: Dict[str, Path] = {
    "Bus": DATA_DIR / "buses.csv",
    "Minibus": DATA_DIR / "minibuses.csv",
    "Coach": DATA_DIR / "coaches.csv",
    "Chinchi": DATA_DIR / "chinchi.csv",
}

VEHICLE_COLORS: Dict[str, str] = {
    "BRT": "#15803D",           # Transit Emerald Green
    "People's Bus": "#DC2626",  # Official Red Bus
    "Pink Bus": "#DB2777",      # Pink Bus Service
    "EV Bus": "#0D9488",        # Electric Teal
    "Double Decker": "#7C3AED", # Royal Violet
    "Coach": "#EA580C",         # Warm Orange
    "Bus": "#0B4F6C",           # Deep Arabian Navy-Teal
    "Minibus": "#0284C7",       # Sky Blue
    "Chinchi": "#D97706",       # Amber Gold
}

VEHICLE_LABELS: Dict[str, str] = {
    "BRT": "BRT Lines",
    "People's Bus": "People's Bus",
    "Pink Bus": "Pink Bus",
    "EV Bus": "EV Bus",
    "Double Decker": "Double Decker",
    "Coach": "Coaches",
    "Bus": "Buses & Minibuses",
    "Minibus": "Minibuses",
    "Chinchi": "Chinchi",
}

VEHICLE_DESCRIPTIONS: Dict[str, str] = {
    "BRT": "Green Line & Orange Line rapid transit corridors.",
    "People's Bus": "Sindh Mass Transit Authority red urban buses.",
    "Pink Bus": "Women-focused dedicated Pink Bus routes.",
    "EV Bus": "Electric bus corridors serving outer and central Karachi.",
    "Double Decker": "Double Decker urban corridor (Model Colony to Tower).",
    "Coach": "Named private coach fleets across longer corridors.",
    "Bus": "City buses and minibuses (grouped in 2024 Zenodo dataset).",
    "Minibus": "Dedicated minibus records (requires verified per-route dataset).",
    "Chinchi": "Local feeder rickshaws (no reusable open-license dataset found yet).",
}

# Standard data transparency / provenance status categories
DATA_CATEGORIES: List[str] = [
    "Independently verified",
    "Source-published",
    "Community-reported",
    "Unverified",
    "Demo",
]

# Standard CSV schema for importing/exporting route files
REQUIRED_ROUTE_CSV_COLUMNS = [
    "route_code",
    "route_name",
    "vehicle_type",
    "stop_order",
    "stop_name",
    "area_name",
    "latitude",
    "longitude",
    "bidirectional",
    "fare_pkr",
    "fare_verified",
    "fare_note",
    "is_demo",
    "data_category",
    "operating_status",
    "verification_status",
    "source_name",
    "source_url",
]

# Gemini defaults
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
PLACEHOLDER_KEY_MARKERS = ("your_gemini_api_key", "paste_your", "replace_with", "changeme")


def get_gemini_api_key() -> str:
    """Return the local environment key first, then Streamlit Cloud secrets."""
    load_project_env(force=False)
    raw = os.getenv("GEMINI_API_KEY", "").strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ("'", '"'):
        raw = raw[1:-1].strip()
    if not raw or any(marker in raw.lower() for marker in PLACEHOLDER_KEY_MARKERS):
        raw = _get_streamlit_secret("GEMINI_API_KEY")
    if not raw:
        return ""
    lowered = raw.lower()
    if any(marker in lowered for marker in PLACEHOLDER_KEY_MARKERS):
        return ""
    return raw


def get_gemini_model() -> str:
    """Return configured model from local env or Streamlit secrets."""
    load_project_env(force=False)
    model = os.getenv("GEMINI_MODEL", "").strip()
    if not model:
        model = _get_streamlit_secret("GEMINI_MODEL")
    if len(model) >= 2 and model[0] == model[-1] and model[0] in ("'", '"'):
        model = model[1:-1].strip()
    return model if model else DEFAULT_GEMINI_MODEL


def get_build_identifier() -> str:
    """Return a short commit identifier when available, without requiring Git metadata."""
    for variable in ("GIT_COMMIT", "SOURCE_VERSION", "COMMIT_SHA"):
        value = os.getenv(variable, "").strip()
        if re.fullmatch(r"[0-9a-fA-F]{7,40}", value):
            return value[:12].lower()

    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=BASE_DIR,
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return "unknown"

    value = result.stdout.strip()
    return value.lower() if re.fullmatch(r"[0-9a-fA-F]{7,40}", value) else "unknown"


def _get_streamlit_secret(name: str) -> str:
    """Read one optional Streamlit secret without failing local/offline startup."""
    from streamlit.errors import StreamlitSecretNotFoundError
    import streamlit as st

    try:
        value = st.secrets.get(name, "")
    except StreamlitSecretNotFoundError:
        return ""
    return str(value).strip() if value is not None else ""


def get_gemini_key_fingerprint() -> str:
    """Return a non-reversible short SHA-256 fingerprint for safe cache keying."""
    key = get_gemini_api_key()
    if not key:
        return "none"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
