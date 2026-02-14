"""
Clipboard image utilities.

Provides helper functions to grab images from the system clipboard
(Ctrl+V / paste from screenshot tools) and save them to disk.
Works with Windows Snipping Tool, Print Screen, browser copy-image, etc.
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QMimeData
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

from config import TEMP_DIR

logger = logging.getLogger(__name__)


def clipboard_has_image() -> bool:
    """Check if the system clipboard currently holds an image."""
    try:
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return False
        mime = clipboard.mimeData()
        if mime is None:
            return False
        return mime.hasImage() or _mime_has_image_url(mime)
    except Exception:
        logger.debug("clipboard_has_image failed", exc_info=True)
        return False


def save_clipboard_image(prefix: str = "paste") -> Optional[Path]:
    """
    Grab the image from the clipboard and save it as a PNG file.

    Args:
        prefix: Filename prefix (e.g. "paste", "fig", "opt").

    Returns:
        Path to the saved PNG file, or None if clipboard has no image.
    """
    try:
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return None

        mime = clipboard.mimeData()
        if mime is None:
            return None

        # Try 1: Direct image data (screenshot, Snipping Tool, etc.)
        if mime.hasImage():
            image = clipboard.image()
            if image is not None and not image.isNull():
                return _save_qimage(image, prefix)

        # Try 2: Image file URL (copied from file explorer or browser)
        if _mime_has_image_url(mime):
            for url in mime.urls():
                file_path = url.toLocalFile()
                if file_path and Path(file_path).exists():
                    ext = Path(file_path).suffix.lower()
                    if ext in {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"}:
                        img = QImage(file_path)
                        if img is not None and not img.isNull():
                            return _save_qimage(img, prefix)

    except Exception:
        logger.warning("save_clipboard_image failed", exc_info=True)

    return None


def _save_qimage(image: QImage, prefix: str) -> Path:
    """Save a QImage to a temp PNG file, cleaned to black & white."""
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{prefix}_{uuid.uuid4().hex[:8]}.png"
    out_path = TEMP_DIR / filename
    image.save(str(out_path), "PNG")

    # Clean to B&W (remove background noise / colours)
    try:
        from PIL import Image as PILImage
        img = PILImage.open(out_path).convert("L")
        bw = img.point(lambda x: 0 if x < 200 else 255, "1")
        bw.convert("RGB").save(out_path, "PNG")
    except Exception:
        pass  # keep original if cleaning fails

    return out_path


def _mime_has_image_url(mime: QMimeData) -> bool:
    """Check if mime data has URLs pointing to image files."""
    try:
        if not mime.hasUrls():
            return False
        for url in mime.urls():
            file_path = url.toLocalFile()
            if file_path:
                ext = Path(file_path).suffix.lower()
                if ext in {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"}:
                    return True
    except Exception:
        pass
    return False
