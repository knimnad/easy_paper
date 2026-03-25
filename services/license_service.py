"""Offline license validation service for Easy Paper.

Implements one-device license verification using Ed25519 signatures.
"""

from __future__ import annotations

import base64
import ctypes
import datetime as dt
import hashlib
import json
import logging
import os
import shutil
import uuid
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from config import APP_NAME, ASSETS_DIR, SETTINGS_DIR

logger = logging.getLogger(__name__)

LICENSE_FILE = SETTINGS_DIR / "license.json"
PUBLIC_KEY_FILE = ASSETS_DIR / "license_public_key.pem"


class LicenseStatus(str, Enum):
    VALID = "valid"
    DISABLED = "disabled"
    MISSING = "missing"
    PUBLIC_KEY_MISSING = "public_key_missing"
    INVALID_FILE = "invalid_file"
    INVALID_SIGNATURE = "invalid_signature"
    PRODUCT_MISMATCH = "product_mismatch"
    DEVICE_MISMATCH = "device_mismatch"
    EXPIRED = "expired"


@dataclass
class ValidationResult:
    status: LicenseStatus
    message: str
    payload: Optional[dict[str, Any]] = None

    @property
    def is_valid(self) -> bool:
        return self.status == LicenseStatus.VALID


def _canonical_payload_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _read_machine_guid() -> str:
    if os.name != "nt":
        return ""
    try:
        import winreg  # type: ignore

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            return str(value).strip()
    except Exception:
        return ""


def _read_system_volume_serial() -> str:
    if os.name != "nt":
        return ""

    try:
        serial_num = ctypes.c_uint32()
        root_path = os.path.splitdrive(os.environ.get("SystemRoot", "C:\\Windows"))[0] + "\\"
        ok = ctypes.windll.kernel32.GetVolumeInformationW(  # type: ignore[attr-defined]
            ctypes.c_wchar_p(root_path),
            None,
            0,
            ctypes.byref(serial_num),
            None,
            None,
            None,
            0,
        )
        if ok:
            return f"{serial_num.value:08X}"
    except Exception:
        pass
    return ""


def _read_computer_name() -> str:
    return os.environ.get("COMPUTERNAME", "").strip()


def _build_device_source_string() -> str:
    parts = [
        _read_machine_guid(),
        _read_system_volume_serial(),
        _read_computer_name(),
        f"mac:{uuid.getnode():012x}",
    ]
    non_empty = [p for p in parts if p]
    return "|".join(non_empty)


def _format_device_id(digest_hex: str) -> str:
    # Human-friendly short ID derived from full SHA256 digest.
    return "EP-" + "-".join(digest_hex[i : i + 4] for i in range(0, 16, 4))


class LicenseService:
    """Validate and install signed offline license files."""

    def __init__(
        self,
        license_path: Path | None = None,
        public_key_path: Path | None = None,
    ) -> None:
        self._license_path = license_path or LICENSE_FILE
        self._public_key_path = public_key_path or PUBLIC_KEY_FILE
        self._device_id_cache: Optional[str] = None

    @property
    def license_path(self) -> Path:
        return self._license_path

    @property
    def public_key_path(self) -> Path:
        return self._public_key_path

    def should_enforce(self) -> bool:
        """License enforcement policy.

        EASY_PAPER_LICENSE_ENFORCE values:
          - 1/true/on/yes: enforce
          - 0/false/off/no: disable
          - auto (default): enforce only if a public key file exists
        """
        mode = os.environ.get("EASY_PAPER_LICENSE_ENFORCE", "auto").strip().lower()
        if mode in {"1", "true", "yes", "on"}:
            return True
        if mode in {"0", "false", "no", "off"}:
            return False
        return self._public_key_path.exists()

    def get_device_id(self) -> str:
        if self._device_id_cache:
            return self._device_id_cache
        source = _build_device_source_string() or "fallback-device"
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest().upper()
        self._device_id_cache = _format_device_id(digest)
        return self._device_id_cache

    def validate_installed_license(self) -> ValidationResult:
        if not self.should_enforce():
            return ValidationResult(
                status=LicenseStatus.DISABLED,
                message="License enforcement disabled for this build.",
            )

        if not self._license_path.exists():
            return ValidationResult(
                status=LicenseStatus.MISSING,
                message="License file not found. Import a valid license to continue.",
            )

        try:
            raw = json.loads(self._license_path.read_text(encoding="utf-8-sig"))
        except Exception:
            return ValidationResult(
                status=LicenseStatus.INVALID_FILE,
                message="License file is unreadable or invalid JSON.",
            )

        return self.validate_license_json(raw)

    def validate_license_json(self, raw: dict[str, Any]) -> ValidationResult:
        if not self._public_key_path.exists():
            return ValidationResult(
                status=LicenseStatus.PUBLIC_KEY_MISSING,
                message=(
                    "License public key file is missing. Add assets/license_public_key.pem "
                    "for production builds."
                ),
            )

        payload = raw.get("payload")
        signature_b64 = raw.get("signature")

        if not isinstance(payload, dict) or not isinstance(signature_b64, str):
            return ValidationResult(
                status=LicenseStatus.INVALID_FILE,
                message="License format invalid. Expected payload + signature fields.",
            )

        try:
            pub = serialization.load_pem_public_key(self._public_key_path.read_bytes())
            if not isinstance(pub, Ed25519PublicKey):
                return ValidationResult(
                    status=LicenseStatus.INVALID_FILE,
                    message="License public key is not Ed25519.",
                )
        except Exception:
            return ValidationResult(
                status=LicenseStatus.INVALID_FILE,
                message="Unable to load license public key file.",
            )

        try:
            signature = base64.b64decode(signature_b64.encode("ascii"), validate=True)
        except Exception:
            return ValidationResult(
                status=LicenseStatus.INVALID_FILE,
                message="License signature is malformed.",
            )

        payload_bytes = _canonical_payload_bytes(payload)
        try:
            pub.verify(signature, payload_bytes)
        except InvalidSignature:
            return ValidationResult(
                status=LicenseStatus.INVALID_SIGNATURE,
                message="License signature verification failed.",
            )
        except Exception:
            return ValidationResult(
                status=LicenseStatus.INVALID_FILE,
                message="Unexpected error during signature verification.",
            )

        product = str(payload.get("product", "")).strip()
        if product != APP_NAME:
            return ValidationResult(
                status=LicenseStatus.PRODUCT_MISMATCH,
                message=f"License product mismatch. Expected '{APP_NAME}'.",
                payload=payload,
            )

        licensed_device = str(payload.get("device_id", "")).strip().upper()
        current_device = self.get_device_id().upper()
        if not licensed_device or licensed_device != current_device:
            return ValidationResult(
                status=LicenseStatus.DEVICE_MISMATCH,
                message=(
                    "License is not for this device. "
                    f"Current device ID: {self.get_device_id()}"
                ),
                payload=payload,
            )

        expires_at = str(payload.get("expires_at", "")).strip()
        if expires_at and expires_at.lower() not in {"lifetime", "never"}:
            try:
                exp_date = dt.date.fromisoformat(expires_at)
                if dt.date.today() > exp_date:
                    return ValidationResult(
                        status=LicenseStatus.EXPIRED,
                        message=f"License expired on {exp_date.isoformat()}.",
                        payload=payload,
                    )
            except ValueError:
                return ValidationResult(
                    status=LicenseStatus.INVALID_FILE,
                    message="License expiry date is invalid.",
                )

        return ValidationResult(
            status=LicenseStatus.VALID,
            message="License valid.",
            payload=payload,
        )

    def install_license_file(self, source_path: Path) -> ValidationResult:
        if not source_path.exists():
            return ValidationResult(
                status=LicenseStatus.INVALID_FILE,
                message="Selected license file does not exist.",
            )

        try:
            raw = json.loads(source_path.read_text(encoding="utf-8-sig"))
        except Exception:
            return ValidationResult(
                status=LicenseStatus.INVALID_FILE,
                message="Selected license file is invalid JSON.",
            )

        result = self.validate_license_json(raw)
        if not result.is_valid:
            return result

        self._license_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, self._license_path)
        logger.info("Installed license file at %s", self._license_path)
        return result
