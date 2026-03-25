"""
Windows secret storage helpers.

Uses DPAPI (CryptProtectData/CryptUnprotectData) to encrypt small secrets for
the current Windows user profile. This is intended for local config secrets
such as API keys.
"""

from __future__ import annotations

import base64
import ctypes
import logging
import os
from ctypes import wintypes

logger = logging.getLogger(__name__)

_DPAPI_PREFIX = "dpapi:"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _bytes_to_blob(data: bytes) -> tuple[_DataBlob, ctypes.Array[ctypes.c_char]]:
    """Create a DATA_BLOB pointing to a stable bytes buffer."""
    buf = ctypes.create_string_buffer(data)
    blob = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf


def _blob_to_bytes(blob: _DataBlob) -> bytes:
    """Convert a DATA_BLOB output into Python bytes."""
    if not blob.pbData or blob.cbData == 0:
        return b""
    return ctypes.string_at(blob.pbData, blob.cbData)


def _free_blob(blob: _DataBlob) -> None:
    """Free DPAPI-allocated memory."""
    if not blob.pbData:
        return
    local_free = ctypes.windll.kernel32.LocalFree
    local_free.argtypes = [wintypes.HLOCAL]
    local_free.restype = wintypes.HLOCAL
    local_free(blob.pbData)


def _protect_bytes(data: bytes) -> bytes:
    """Encrypt bytes with Windows DPAPI."""
    if os.name != "nt":
        raise RuntimeError("DPAPI is only available on Windows")

    in_blob, _buf = _bytes_to_blob(data)
    out_blob = _DataBlob()

    crypt_protect_data = ctypes.windll.crypt32.CryptProtectData
    crypt_protect_data.argtypes = [
        ctypes.POINTER(_DataBlob),   # pDataIn
        wintypes.LPCWSTR,            # szDataDescr
        ctypes.c_void_p,             # pOptionalEntropy
        ctypes.c_void_p,             # pvReserved
        ctypes.c_void_p,             # pPromptStruct
        wintypes.DWORD,              # dwFlags
        ctypes.POINTER(_DataBlob),   # pDataOut
    ]
    crypt_protect_data.restype = wintypes.BOOL

    ok = crypt_protect_data(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise ctypes.WinError()

    try:
        return _blob_to_bytes(out_blob)
    finally:
        _free_blob(out_blob)


def _unprotect_bytes(data: bytes) -> bytes:
    """Decrypt bytes with Windows DPAPI."""
    if os.name != "nt":
        raise RuntimeError("DPAPI is only available on Windows")

    in_blob, _buf = _bytes_to_blob(data)
    out_blob = _DataBlob()

    crypt_unprotect_data = ctypes.windll.crypt32.CryptUnprotectData
    crypt_unprotect_data.argtypes = [
        ctypes.POINTER(_DataBlob),   # pDataIn
        ctypes.POINTER(wintypes.LPWSTR),  # ppszDataDescr
        ctypes.c_void_p,             # pOptionalEntropy
        ctypes.c_void_p,             # pvReserved
        ctypes.c_void_p,             # pPromptStruct
        wintypes.DWORD,              # dwFlags
        ctypes.POINTER(_DataBlob),   # pDataOut
    ]
    crypt_unprotect_data.restype = wintypes.BOOL

    description = wintypes.LPWSTR()
    ok = crypt_unprotect_data(
        ctypes.byref(in_blob),
        ctypes.byref(description),
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise ctypes.WinError()

    try:
        return _blob_to_bytes(out_blob)
    finally:
        _free_blob(out_blob)
        if description:
            ctypes.windll.kernel32.LocalFree(description)


def encrypt_secret(plaintext: str) -> str:
    """
    Encrypt a secret for local storage.

    Returns a prefixed string (dpapi:<base64>) when DPAPI encryption succeeds.
    If DPAPI is unavailable, returns the input unchanged for compatibility.
    """
    if not plaintext:
        return ""

    if os.name != "nt":
        return plaintext

    try:
        protected = _protect_bytes(plaintext.encode("utf-8"))
        return _DPAPI_PREFIX + base64.b64encode(protected).decode("ascii")
    except Exception as exc:
        logger.warning("Failed to DPAPI-encrypt secret; storing compatibility value: %s", exc)
        return plaintext


def decrypt_secret(stored_value: str) -> str:
    """
    Decrypt a stored secret value.

    Supports:
    - DPAPI-prefixed values (`dpapi:<base64>`)
    - legacy/plain values (returned as-is for migration compatibility)
    """
    if not stored_value:
        return ""

    if not stored_value.startswith(_DPAPI_PREFIX):
        return stored_value

    payload = stored_value[len(_DPAPI_PREFIX):]
    if not payload:
        return ""

    if os.name != "nt":
        logger.warning("Cannot decrypt DPAPI secret on non-Windows platform.")
        return ""

    try:
        protected = base64.b64decode(payload.encode("ascii"), validate=True)
        return _unprotect_bytes(protected).decode("utf-8")
    except Exception as exc:
        logger.warning("Failed to decrypt DPAPI secret: %s", exc)
        return ""
