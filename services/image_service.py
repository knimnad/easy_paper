"""
Image processing service.

Handles bounding-box-to-pixel conversion and image cropping using Pillow.
Used to extract figures and image-based options from the source scan.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

from config import TEMP_DIR
from models.question import BoundingBox, Question, OptionType

logger = logging.getLogger(__name__)


class ImageService:
    """Crop regions from scanned images using Gemini bounding boxes."""

    def __init__(self, output_dir: Optional[Path] = None):
        self._output_dir = output_dir or TEMP_DIR
        self._output_dir.mkdir(parents=True, exist_ok=True)

    # ── Public API ─────────────────────────────────────────────────

    def process_question(self, question: Question) -> Question:
        """
        Crop all image-based options and figures for a question.

        Modifies the question *in-place* by setting `image_path` on each
        OptionItem and Figure that has a bounding box.

        Args:
            question: The Question whose image regions need cropping.

        Returns:
            The same Question instance (mutated).
        """
        if question.source_image_path is None:
            logger.warning("Question %s has no source image.", question.id)
            return question

        src_img = Image.open(question.source_image_path)
        img_w, img_h = src_img.size

        # Crop image-based options
        for opt in question.options:
            if opt.option_type == OptionType.IMAGE and opt.bbox is not None:
                filename = f"{question.id}_opt_{opt.label}.png"
                opt.image_path = self.crop_region(
                    src_img, opt.bbox, img_w, img_h, filename
                )
                logger.info("Cropped option %s → %s", opt.label, opt.image_path)

        # Crop figures
        for idx, fig in enumerate(question.figures):
            filename = f"{question.id}_fig_{idx}.png"
            fig.image_path = self.crop_region(
                src_img, fig.bbox, img_w, img_h, filename
            )
            logger.info("Cropped figure %d → %s", idx, fig.image_path)

        return question

    def crop_region(
        self,
        src_img: Image.Image,
        bbox: BoundingBox,
        img_width: int,
        img_height: int,
        filename: str,
    ) -> Path:
        """
        Crop a region from the source image using a normalized bounding box.

        Args:
            src_img: The full source PIL Image.
            bbox: Normalized bounding box (0-1000 scale).
            img_width: Source image width in pixels.
            img_height: Source image height in pixels.
            filename: Output filename for the crop.

        Returns:
            Path to the saved cropped image.
        """
        left, upper, right, lower = bbox.to_pixel_coords(img_width, img_height)

        # Ensure minimum crop dimensions (at least 1x1)
        if right <= left:
            right = left + 1
        if lower <= upper:
            lower = upper + 1

        cropped = src_img.crop((left, upper, right, lower))

        out_path = self._output_dir / filename
        cropped.save(out_path, "PNG")
        return out_path

    # ── Utilities ──────────────────────────────────────────────────

    @staticmethod
    def load_image_as_array(path: Path) -> np.ndarray:
        """Load an image file as a NumPy array (for advanced processing)."""
        img = Image.open(path).convert("RGB")
        return np.array(img)

    @staticmethod
    def get_image_dimensions(path: Path) -> tuple[int, int]:
        """Return (width, height) of an image file without fully loading it."""
        with Image.open(path) as img:
            return img.size

    def cleanup_temp(self) -> None:
        """Remove all temporary cropped images."""
        for f in self._output_dir.glob("*.png"):
            try:
                f.unlink()
            except OSError:
                pass
