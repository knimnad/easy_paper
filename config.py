"""
Application-wide configuration and constants.
"""

import os
import json
from pathlib import Path

APP_NAME = "Easy Paper"
APP_VERSION = "1.0.0"

# Export/preview page geometry (A4 portrait)
A4_WIDTH_MM = 210.0
A4_HEIGHT_MM = 297.0
PAGE_MARGIN_MM = 20.0


# Directories
APP_DIR = Path(__file__).parent.resolve()
ASSETS_DIR = APP_DIR / "assets"
TEMP_DIR = APP_DIR / "temp"
TEMP_DIR.mkdir(exist_ok=True)
ENV_FILE = APP_DIR / ".env"

# Settings file location (in user's home directory)
SETTINGS_DIR = Path.home() / ".easy_paper"
SETTINGS_DIR.mkdir(exist_ok=True)
SETTINGS_FILE = SETTINGS_DIR / "settings.json"

# Default settings
DEFAULT_SETTINGS = {
    "gemini_api_key": "",
    "gemini_model": "gemini-2.5-flash",
    "groq_api_key": "",
    "groq_model": "meta-llama/llama-4-scout-17b-16e-instruct",
    "active_provider": "gemini",        # "gemini" or "groq"
    "default_export_dir": str(Path.home() / "Documents"),
    "max_image_width_inches": 2.8,
    "font_name": "Times New Roman",
    "font_size_pt": 11,
    "option_columns": 2,
    "paper_title": "Examination Paper",
}


def _load_dotenv() -> None:
    """Load KEY=VALUE entries from the project .env file into os.environ."""
    if not ENV_FILE.exists():
        return

    try:
        for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if not key:
                continue

            # Strip matching single/double quotes around values.
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"\"", "'"}:
                value = value[1:-1]

            # Do not override already-exported process variables.
            if key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


def load_settings() -> dict:
    """Load settings from disk, falling back to defaults."""
    _load_dotenv()

    settings = DEFAULT_SETTINGS.copy()
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8-sig") as f:
                saved = json.load(f)
            settings.update(saved)
        except (json.JSONDecodeError, IOError):
            pass

    # Environment variables (including .env) take precedence.
    env_gemini = os.environ.get("GEMINI_API_KEY", "")
    if env_gemini:
        settings["gemini_api_key"] = env_gemini

    env_groq = os.environ.get("GROQ_API_KEY", "")
    if env_groq:
        settings["groq_api_key"] = env_groq

    return settings


def save_settings(settings: dict) -> None:
    """Persist settings to disk."""
    with open(SETTINGS_FILE, "w", encoding="utf-8-sig") as f:
        json.dump(settings, f, indent=2)
