"""Project-local interpreter bootstrap tweaks.

Ensures Windows native DLL search path includes bundled runtime directories
needed by Paddle and related packages.
"""

from __future__ import annotations

import os
import sys
import ctypes
from pathlib import Path

if os.name == "nt" and hasattr(os, "add_dll_directory"):
    _handles: list[object] = []
    _candidates = [
        Path(sys.executable).resolve().parent,
        Path(sys.prefix).resolve() / "Lib" / "site-packages" / "PyQt6" / "Qt6" / "bin",
        Path(sys.prefix).resolve() / "Lib" / "site-packages" / "sklearn" / ".libs",
        Path(sys.prefix).resolve() / "Lib" / "site-packages" / "paddle" / "libs",
    ]
    for _cand in _candidates:
        try:
            if _cand.exists():
                _handles.append(os.add_dll_directory(str(_cand)))
        except Exception:
            continue

    runtime_names = ("vcomp140.dll", "msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
    for _name in runtime_names:
        for _cand in _candidates:
            _dll = _cand / _name
            if not _dll.exists():
                continue
            try:
                ctypes.CDLL(str(_dll))
                break
            except Exception:
                continue
