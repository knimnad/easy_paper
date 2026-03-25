"""
Application-wide configuration and constants.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from services.secret_store import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

APP_NAME = "Easy Paper"
APP_VERSION = "1.0.0"

# Export/preview page geometry (A4 portrait)
A4_WIDTH_MM = 210.0
A4_HEIGHT_MM = 297.0
PAGE_MARGIN_MM = 20.0


# Directories
APP_DIR = Path(__file__).parent.resolve()
ASSETS_DIR = APP_DIR / "assets"
ENV_FILE = APP_DIR / ".env"

# User data location (always writable, including installed Program Files builds)
SETTINGS_DIR = Path.home() / ".easy_paper"
SETTINGS_DIR.mkdir(exist_ok=True)
SETTINGS_FILE = SETTINGS_DIR / "settings.json"
TEMP_DIR = SETTINGS_DIR / "temp"
TEMP_DIR.mkdir(exist_ok=True)

_SECRET_FIELDS = {
    "gemini_api_key": "gemini_api_key_enc",
    "groq_api_key": "groq_api_key_enc",
}

# Default settings
DEFAULT_SETTINGS = {
    "gemini_api_key": "",
    "gemini_api_key_enc": "",
    "gemini_model": "gemini-2.5-flash",
    "groq_api_key": "",
    "groq_api_key_enc": "",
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


def _read_saved_secret(saved: dict, plain_field: str) -> str:
    """Return decrypted secret if present, otherwise legacy/plain secret."""
    enc_field = _SECRET_FIELDS[plain_field]
    enc_value = str(saved.get(enc_field, "") or "").strip()
    if enc_value:
        decrypted = decrypt_secret(enc_value)
        if decrypted:
            return decrypted

    return str(saved.get(plain_field, "") or "").strip()


def _secret_needs_migration(saved: dict, plain_field: str) -> bool:
    """Detect whether plaintext keys or missing encrypted keys need rewrite."""
    enc_field = _SECRET_FIELDS[plain_field]
    plain_value = str(saved.get(plain_field, "") or "").strip()
    enc_value = str(saved.get(enc_field, "") or "").strip()

    if plain_value:
        return True
    if not plain_value and not enc_value:
        return False
    return False


def _persist_settings(settings: dict) -> None:
    """Persist settings with secrets encrypted and plaintext key fields cleared."""
    persisted = dict(settings)

    for plain_field, enc_field in _SECRET_FIELDS.items():
        secret = str(settings.get(plain_field, "") or "").strip()
        persisted[enc_field] = encrypt_secret(secret) if secret else ""
        persisted[plain_field] = ""

    SETTINGS_DIR.mkdir(exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8-sig") as f:
        json.dump(persisted, f, indent=2)


def load_settings() -> dict:
    """Load settings from disk, falling back to defaults."""
    _load_dotenv()

    settings = DEFAULT_SETTINGS.copy()
    saved: dict = {}
    migration_needed = False

    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8-sig") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    saved = loaded
            settings.update(saved)

            for plain_field in _SECRET_FIELDS:
                settings[plain_field] = _read_saved_secret(saved, plain_field)
                if _secret_needs_migration(saved, plain_field):
                    migration_needed = True
        except (json.JSONDecodeError, IOError):
            pass

    # Environment variables (including .env) take precedence.
    env_gemini = os.environ.get("GEMINI_API_KEY", "")
    if env_gemini:
        settings["gemini_api_key"] = env_gemini

    env_groq = os.environ.get("GROQ_API_KEY", "")
    if env_groq:
        settings["groq_api_key"] = env_groq

    # Keep encrypted keys internal-only; callers should only use plaintext runtime values.
    for enc_field in _SECRET_FIELDS.values():
        settings.pop(enc_field, None)

    # Auto-migrate legacy plaintext keys to encrypted storage.
    if migration_needed:
        try:
            _persist_settings(settings)
        except OSError as exc:
            logger.warning("Failed to persist migrated encrypted settings: %s", exc)

    return settings


def save_settings(settings: dict) -> None:
    """Persist settings to disk."""
    _persist_settings(settings)
