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

        For image options, supports two modes:
          1. Per-option bbox (if LLM returned individual bounding boxes)
          2. Options-section grid splitting (if LLM returned a single bbox
             covering all options + a grid layout like [3, 2])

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

        # ── Crop image-based options ──────────────────────────────
        image_opts = [o for o in question.options if o.option_type == OptionType.IMAGE]
        opts_with_bbox = [o for o in image_opts if o.bbox is not None]

        if opts_with_bbox:
            # Mode 1: Per-option bounding boxes
            for opt in opts_with_bbox:
                filename = f"{question.id}_opt_{opt.label}.png"
                opt.image_path = self.crop_region(
                    src_img, opt.bbox, img_w, img_h, filename
                )
                logger.info("Cropped option %s → %s", opt.label, opt.image_path)

        elif image_opts and hasattr(question, 'raw_json') and question.raw_json:
            # Mode 2: Grid-based splitting from options_section
            section_bbox = question.raw_json.get("_options_section_bbox")
            grid = question.raw_json.get("_options_grid")

            if section_bbox is not None and grid:
                self._split_options_by_grid(
                    src_img, img_w, img_h, question, image_opts,
                    section_bbox, grid,
                )

        # ── Crop figures ──────────────────────────────────────────
        for idx, fig in enumerate(question.figures):
            if fig.bbox is not None:
                filename = f"{question.id}_fig_{idx}.png"
                fig.image_path = self.crop_region(
                    src_img, fig.bbox, img_w, img_h, filename
                )
                logger.info("Cropped figure %d → %s", idx, fig.image_path)

        return question

    def _split_options_by_grid(
        self,
        src_img: Image.Image,
        img_w: int,
        img_h: int,
        question: Question,
        image_opts: list,
        section_bbox: BoundingBox,
        grid: list[int],
    ) -> None:
        """Split the options-section bounding box into individual option images.

        The grid is an array like [3, 2] meaning 3 options in the first row
        and 2 in the second row.  The section_bbox covers the entire options
        area.  We divide it into rows (equal height), then divide each row
        into cells (equal width per option in that row).

        Each cell is cropped and assigned to the corresponding option.
        """
        # Convert section bbox to pixel coordinates
        left, top, right, bottom = section_bbox.to_pixel_coords(img_w, img_h)
        section_w = right - left
        section_h = bottom - top

        if section_w < 10 or section_h < 10:
            logger.warning("Options section too small: %dx%d", section_w, section_h)
            return

        total_rows = len(grid)
        row_height = section_h / total_rows

        opt_idx = 0
        for row_i, cols_in_row in enumerate(grid):
            if cols_in_row <= 0:
                continue
            col_width = section_w / cols_in_row
            row_top = top + int(row_i * row_height)
            row_bottom = top + int((row_i + 1) * row_height)

            for col_i in range(cols_in_row):
                if opt_idx >= len(image_opts):
                    break
                opt = image_opts[opt_idx]
                opt_idx += 1

                cell_left = left + int(col_i * col_width)
                cell_right = left + int((col_i + 1) * col_width)

                # Add small padding (2px) to avoid cutting edges
                crop_box = (
                    max(0, cell_left - 2),
                    max(0, row_top - 2),
                    min(img_w, cell_right + 2),
                    min(img_h, row_bottom + 2),
                )

                cropped = src_img.crop(crop_box)
                cropped = self._auto_trim(cropped, margin=4)
                cropped = self._clean_to_bw(cropped)
                filename = f"{question.id}_opt_{opt.label}.png"
                out_path = self._output_dir / filename
                cropped.save(out_path, "PNG")
                opt.image_path = out_path
                logger.info(
                    "Grid-cropped option %s (row %d, col %d) → %s",
                    opt.label, row_i, col_i, out_path,
                )

    def crop_region(
        self,
        src_img: Image.Image,
        bbox: BoundingBox,
        img_width: int,
        img_height: int,
        filename: str,
        padding_pct: float = 0.03,
    ) -> Path:
        """
        Crop a region from the source image using a normalized bounding box.

        Applies generous padding around the crop to avoid cutting off content,
        then auto-trims excess whitespace from the result edges.

        Args:
            src_img: The full source PIL Image.
            bbox: Normalized bounding box (0-1000 scale).
            img_width: Source image width in pixels.
            img_height: Source image height in pixels.
            filename: Output filename for the crop.
            padding_pct: Extra padding as a fraction of image dimensions (default 3%).

        Returns:
            Path to the saved cropped image.
        """
        left, upper, right, lower = bbox.to_pixel_coords(img_width, img_height)

        # Add generous padding so content is never cut off
        pad_x = int(img_width * padding_pct)
        pad_y = int(img_height * padding_pct)
        left = max(0, left - pad_x)
        upper = max(0, upper - pad_y)
        right = min(img_width, right + pad_x)
        lower = min(img_height, lower + pad_y)

        # Ensure minimum crop dimensions (at least 1x1)
        if right <= left:
            right = left + 1
        if lower <= upper:
            lower = upper + 1

        cropped = src_img.crop((left, upper, right, lower))

        # Auto-trim whitespace borders for a cleaner result
        cropped = self._auto_trim(cropped, margin=6)

        # Clean to black & white (remove background noise and colours)
        cropped = self._clean_to_bw(cropped)

        out_path = self._output_dir / filename
        cropped.save(out_path, "PNG")
        return out_path

    @staticmethod
    def _auto_trim(img: Image.Image, margin: int = 6,
                   bg_threshold: int = 245) -> Image.Image:
        """Trim whitespace borders from an image, keeping a small margin.

        Detects the bounding box of non-white pixels and crops to that area
        plus a small margin.  This cleans up over-generous LLM bounding boxes
        without cutting into actual content.

        Args:
            img: The PIL Image to trim.
            margin: Pixels of whitespace to keep around the content.
            bg_threshold: Pixel value above which a pixel is considered "white".

        Returns:
            Trimmed image (or original if trimming fails).
        """
        try:
            arr = np.array(img.convert("RGB"))
            # Find pixels that are NOT white (below threshold on any channel)
            non_white = np.any(arr < bg_threshold, axis=2)

            if not non_white.any():
                return img  # Entirely white — return as-is

            rows = np.any(non_white, axis=1)
            cols = np.any(non_white, axis=0)
            rmin, rmax = np.where(rows)[0][[0, -1]]
            cmin, cmax = np.where(cols)[0][[0, -1]]

            # Add margin
            h, w = arr.shape[:2]
            rmin = max(0, rmin - margin)
            rmax = min(h - 1, rmax + margin)
            cmin = max(0, cmin - margin)
            cmax = min(w - 1, cmax + margin)

            return img.crop((cmin, rmin, cmax + 1, rmax + 1))
        except Exception:
            return img  # Never crash — return original on error

    @staticmethod
    def _clean_to_bw(img: Image.Image, threshold: int = 180) -> Image.Image:
        """Convert an image to clean black & white.

        Removes background noise, watermarks, and coloured artefacts while
        preserving black text, lines, and diagrams.

        Process:
          1. Convert to grayscale
          2. Apply threshold — pixels darker than *threshold* become black,
             everything else becomes white
          3. Convert back to RGB so it displays normally everywhere

        Args:
            img: The PIL Image to clean.
            threshold: Grayscale cutoff (0-255). Pixels below this are kept
                       as black; above become white.  Default 180 works well
                       for scanned exam papers.

        Returns:
            Cleaned black & white image (RGB mode).
        """
        try:
            gray = img.convert("L")
            bw = gray.point(lambda x: 0 if x < threshold else 255, "1")
            return bw.convert("RGB")
        except Exception:
            return img  # Never crash — return original on error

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
