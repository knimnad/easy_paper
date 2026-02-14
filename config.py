"""
Application-wide configuration and constants.
"""

import os
import json
from pathlib import Path

APP_NAME = "Easy Paper"
APP_VERSION = "1.0.0"

# Directories
APP_DIR = Path(__file__).parent.resolve()
ASSETS_DIR = APP_DIR / "assets"
TEMP_DIR = APP_DIR / "temp"
TEMP_DIR.mkdir(exist_ok=True)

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


def load_settings() -> dict:
    """Load settings from disk, falling back to defaults."""
    settings = DEFAULT_SETTINGS.copy()
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            settings.update(saved)
        except (json.JSONDecodeError, IOError):
            pass
    # Also check environment variables for API keys
    env_gemini = os.environ.get("GEMINI_API_KEY", "")
    if env_gemini and not settings["gemini_api_key"]:
        settings["gemini_api_key"] = env_gemini
    env_groq = os.environ.get("GROQ_API_KEY", "")
    if env_groq and not settings["groq_api_key"]:
        settings["groq_api_key"] = env_groq
    return settings


def save_settings(settings: dict) -> None:
    """Persist settings to disk."""
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)
