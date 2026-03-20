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
from PIL import Image, ImageEnhance, ImageOps

from config import TEMP_DIR
from models.question import BoundingBox, Figure, OptionType, Question
from services.local_layout_service import LocalLayoutRegions, LocalLayoutService

logger = logging.getLogger(__name__)


class ImageService:
    """Crop regions from scanned images.

    Primary mode: local layout detection via PaddleOCR (PP-StructureV3).
    Fallback mode: Gemini-provided bounding boxes/grid data.
    """

    def __init__(self, output_dir: Optional[Path] = None):
        self._output_dir = output_dir or TEMP_DIR
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._local_layout = LocalLayoutService()

    def process_question(self, question: Question) -> Question:
        """
        Crop all image-based options and figures for a question.

        Region resolution order:
          1. Local PaddleOCR layout regions (preferred)
          2. Gemini per-item bounding boxes (fallback)
          3. Gemini options_section + grid split (fallback)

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

        # 1) Local layout (ignores Gemini coordinates)
        regions = self._local_layout.detect_regions(question, img_w, img_h)
        if regions is not None:
            self._apply_local_regions(src_img, img_w, img_h, question, regions)

        # 2) Gemini fallback for unresolved image options
        image_opts = [
            o
            for o in question.options
            if o.option_type == OptionType.IMAGE and o.image_path is None
        ]
        opts_with_bbox = [
            o
            for o in image_opts
            if o.bbox is not None and self._is_usable_bbox(o.bbox, img_w, img_h)
        ]

        if opts_with_bbox:
            for opt in opts_with_bbox:
                filename = f"{question.id}_opt_{opt.label}.png"
                opt.image_path = self.crop_region(
                    src_img, opt.bbox, img_w, img_h, filename
                )
        elif image_opts and hasattr(question, "raw_json") and question.raw_json:
            section_bbox = question.raw_json.get("_options_section_bbox")
            grid = question.raw_json.get("_options_grid")
            if (
                section_bbox is not None
                and grid
                and self._is_usable_bbox(section_bbox, img_w, img_h)
            ):
                self._split_options_by_grid(
                    src_img,
                    img_w,
                    img_h,
                    question,
                    image_opts,
                    section_bbox,
                    grid,
                )

        # 3) Gemini fallback for unresolved figures
        for idx, fig in enumerate(question.figures):
            if (
                fig.image_path is None
                and fig.bbox is not None
                and self._is_usable_bbox(fig.bbox, img_w, img_h)
            ):
                filename = f"{question.id}_fig_{idx}.png"
                fig.image_path = self.crop_region(
                    src_img,
                    fig.bbox,
                    img_w,
                    img_h,
                    filename,
                    padding_pct=0.04,
                    auto_trim=False,
                    prune_edge_noise=True,
                )

        return question

    def _apply_local_regions(
        self,
        src_img: Image.Image,
        img_w: int,
        img_h: int,
        question: Question,
        regions: LocalLayoutRegions,
    ) -> None:
        """Apply local layout boxes to figures and image options."""
        image_opts = [o for o in question.options if o.option_type == OptionType.IMAGE]

        for idx, box in enumerate(regions.option_boxes):
            if idx >= len(image_opts):
                break
            opt = image_opts[idx]
            filename = f"{question.id}_opt_{opt.label}.png"
            opt.image_path = self._crop_pixel_region(
                src_img, box, img_w, img_h, filename
            )

        # If LLM omitted figures but local detector found one, create slots.
        while len(question.figures) < len(regions.figure_boxes):
            question.figures.append(Figure(bbox=None, image_path=None, caption=""))

        for idx, box in enumerate(regions.figure_boxes):
            if idx >= len(question.figures):
                break
            fig = question.figures[idx]
            filename = f"{question.id}_fig_{idx}.png"
            fig.image_path = self._crop_pixel_region(
                src_img,
                box,
                img_w,
                img_h,
                filename,
                padding_px=16,
                auto_trim=False,
                prune_edge_noise=True,
            )

    def _crop_pixel_region(
        self,
        src_img: Image.Image,
        box: tuple[int, int, int, int],
        img_w: int,
        img_h: int,
        filename: str,
        padding_px: int = 8,
        auto_trim: bool = True,
        trim_margin: int = 6,
        prune_edge_noise: bool = False,
    ) -> Optional[Path]:
        """Crop using absolute pixel coordinates and save PNG."""
        left, upper, right, lower = box

        left = max(0, left - padding_px)
        upper = max(0, upper - padding_px)
        right = min(img_w, right + padding_px)
        lower = min(img_h, lower + padding_px)

        if right <= left:
            right = min(img_w, left + 1)
        if lower <= upper:
            lower = min(img_h, upper + 1)

        cropped = src_img.crop((left, upper, right, lower))
        if auto_trim:
            cropped = self._auto_trim(cropped, margin=trim_margin)
        cropped = self._preserve_scan_quality(cropped)
        cropped = self._clean_scan_background(cropped)
        if prune_edge_noise:
            cropped = self._trim_edge_noise(cropped)

        if not self._has_visible_content(cropped):
            logger.info("Skipping near-empty local crop: %s", filename)
            return None

        out_path = self._output_dir / filename
        cropped.save(out_path, "PNG")
        return out_path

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
        and 2 in the second row. The section_bbox covers the entire options
        area. We divide it into rows (equal height), then divide each row
        into cells (equal width per option in that row).

        Each cell is cropped and assigned to the corresponding option.
        """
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

                crop_box = (
                    max(0, cell_left - 2),
                    max(0, row_top - 2),
                    min(img_w, cell_right + 2),
                    min(img_h, row_bottom + 2),
                )

                cropped = src_img.crop(crop_box)
                cropped = self._auto_trim(cropped, margin=4)
                cropped = self._preserve_scan_quality(cropped)
                cropped = self._clean_scan_background(cropped)
                filename = f"{question.id}_opt_{opt.label}.png"
                out_path = self._output_dir / filename
                cropped.save(out_path, "PNG")
                opt.image_path = out_path

    def crop_region(
        self,
        src_img: Image.Image,
        bbox: BoundingBox,
        img_width: int,
        img_height: int,
        filename: str,
        padding_pct: float = 0.03,
        auto_trim: bool = True,
        trim_margin: int = 6,
        prune_edge_noise: bool = False,
    ) -> Optional[Path]:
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
            padding_pct: Extra padding as a fraction of image dimensions.

        Returns:
            Path to the saved cropped image, or None if crop is near-empty.
        """
        left, upper, right, lower = bbox.to_pixel_coords(img_width, img_height)

        pad_x = int(img_width * padding_pct)
        pad_y = int(img_height * padding_pct)
        left = max(0, left - pad_x)
        upper = max(0, upper - pad_y)
        right = min(img_width, right + pad_x)
        lower = min(img_height, lower + pad_y)

        if right <= left:
            right = left + 1
        if lower <= upper:
            lower = upper + 1

        cropped = src_img.crop((left, upper, right, lower))
        if auto_trim:
            cropped = self._auto_trim(cropped, margin=trim_margin)
        cropped = self._preserve_scan_quality(cropped)
        cropped = self._clean_scan_background(cropped)
        if prune_edge_noise:
            cropped = self._trim_edge_noise(cropped)

        if not self._has_visible_content(cropped):
            logger.info("Skipping near-empty bbox crop: %s", filename)
            return None

        out_path = self._output_dir / filename
        cropped.save(out_path, "PNG")
        return out_path

    @staticmethod
    def _is_usable_bbox(
        bbox: BoundingBox,
        img_width: int,
        img_height: int,
        min_side_px: int = 12,
        min_area_px: int = 300,
    ) -> bool:
        """Return False for placeholder/tiny boxes like [0,0,0,0]."""
        try:
            left, upper, right, lower = bbox.to_pixel_coords(img_width, img_height)
        except Exception:
            return False

        w = right - left
        h = lower - upper
        return w >= min_side_px and h >= min_side_px and (w * h) >= min_area_px

    @staticmethod
    def _has_visible_content(
        img: Image.Image,
        min_dark_px: int = 120,
        min_dark_ratio: float = 0.002,
    ) -> bool:
        """Return True when the crop contains meaningful dark content."""
        try:
            arr = np.array(img.convert("L"))
            dark = int(np.count_nonzero(arr < 220))
            total = max(1, arr.shape[0] * arr.shape[1])
            return dark >= min_dark_px and (dark / total) >= min_dark_ratio
        except Exception:
            return True

    @staticmethod
    def _auto_trim(img: Image.Image, margin: int = 6, bg_threshold: int = 245) -> Image.Image:
        """Trim whitespace borders from an image, keeping a small margin."""
        try:
            arr = np.array(img.convert("RGB"))
            non_white = np.any(arr < bg_threshold, axis=2)

            if not non_white.any():
                return img

            rows = np.any(non_white, axis=1)
            cols = np.any(non_white, axis=0)
            rmin, rmax = np.where(rows)[0][[0, -1]]
            cmin, cmax = np.where(cols)[0][[0, -1]]

            h, w = arr.shape[:2]
            rmin = max(0, rmin - margin)
            rmax = min(h - 1, rmax + margin)
            cmin = max(0, cmin - margin)
            cmax = min(w - 1, cmax + margin)

            return img.crop((cmin, rmin, cmax + 1, rmax + 1))
        except Exception:
            return img

    @staticmethod
    def _preserve_scan_quality(img: Image.Image) -> Image.Image:
        """Keep the crop close to source quality (no hard binarization)."""
        try:
            return img.convert("RGB")
        except Exception:
            return img

    @staticmethod
    def _clean_to_bw(img: Image.Image, threshold: int = 200) -> Image.Image:
        """Convert an image to clean black & white."""
        try:
            gray = img.convert("L")
            bw = gray.point(lambda x: 0 if x < threshold else 255, "1")
            return bw.convert("RGB")
        except Exception:
            return img

    @staticmethod
    def _trim_edge_noise(img: Image.Image) -> Image.Image:
        """Trim narrow edge-connected noise strips when separated from the main figure."""
        try:
            arr = np.array(img.convert("L"))
            ink = arr < 225
            if not ink.any():
                return img

            col_has_ink = np.any(ink, axis=0)
            segments: list[tuple[int, int]] = []
            start = None
            for idx, has_ink in enumerate(col_has_ink):
                if has_ink and start is None:
                    start = idx
                elif not has_ink and start is not None:
                    segments.append((start, idx - 1))
                    start = None
            if start is not None:
                segments.append((start, len(col_has_ink) - 1))

            if len(segments) < 2:
                return img

            width = arr.shape[1]
            left, right = 0, width

            first_start, first_end = segments[0]
            second_start, _ = segments[1]
            first_w = first_end - first_start + 1
            gap_w = second_start - first_end - 1
            main_w = max((b - a + 1) for a, b in segments[1:])
            if first_start == 0 and first_w <= max(18, int(width * 0.12)) and gap_w >= max(10, int(width * 0.035)) and first_w < main_w * 0.45:
                left = second_start

            if len(segments) >= 2:
                pen_start, pen_end = segments[-2]
                last_start, last_end = segments[-1]
                last_w = last_end - last_start + 1
                gap_w = last_start - pen_end - 1
                main_w = max((b - a + 1) for a, b in segments[:-1])
                if last_end == width - 1 and last_w <= max(18, int(width * 0.12)) and gap_w >= max(10, int(width * 0.035)) and last_w < main_w * 0.45:
                    right = last_start

            if right - left < max(40, int(width * 0.5)):
                return img
            if left <= 0 and right >= width:
                return ImageService._erase_edge_glyph_stripes(img)
            trimmed = img.crop((left, 0, right, img.height))
            return ImageService._erase_edge_glyph_stripes(trimmed)
        except Exception:
            return img

    @staticmethod
    def _erase_edge_glyph_stripes(img: Image.Image) -> Image.Image:
        """Whiten OCR-like glyph strips near left/right crop edges."""
        try:
            import cv2  # type: ignore
        except Exception:
            return img

        try:
            arr = np.array(img.convert("L"))
            _, bw = cv2.threshold(arr, 215, 255, cv2.THRESH_BINARY_INV)
            num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
            if num_labels <= 1:
                return img

            h, w = arr.shape
            edge_band = max(18, int(w * 0.28))
            max_comp_w = max(10, int(w * 0.10))
            max_comp_h = max(14, int(h * 0.22))

            left_ids: list[int] = []
            right_ids: list[int] = []
            left_x: list[float] = []
            right_x: list[float] = []
            tiny_edge_ids: list[int] = []

            for idx in range(1, num_labels):
                x, y, cw, ch, area = stats[idx]

                # Remove tiny speckle components touching hard edges.
                if area <= 28 and cw <= 4 and ((x <= 2) or (x + cw >= w - 2)):
                    tiny_edge_ids.append(idx)
                    continue

                if area < 14 or area > 950:
                    continue
                if cw > max_comp_w or ch > max_comp_h:
                    continue

                cx = x + (cw / 2.0)
                if x <= edge_band:
                    left_ids.append(idx)
                    left_x.append(cx)
                elif x + cw >= w - edge_band:
                    right_ids.append(idx)
                    right_x.append(cx)

            out = np.array(img.convert("RGB"))
            for idx in tiny_edge_ids:
                out[labels == idx] = 255

            if len(left_ids) >= 4 and (np.std(left_x) if left_x else 999.0) <= max(14.0, w * 0.04):
                for idx in left_ids:
                    out[labels == idx] = 255

            if len(right_ids) >= 4 and (np.std(right_x) if right_x else 999.0) <= max(14.0, w * 0.04):
                for idx in right_ids:
                    out[labels == idx] = 255

            return Image.fromarray(out, mode="RGB")
        except Exception:
            return img

    @staticmethod
    def _clean_scan_background(img: Image.Image) -> Image.Image:
        """Lightly whiten scan background/noise for diagram-like crops."""
        try:
            rgb = img.convert("RGB")
            arr = np.array(rgb)
            gray = arr.mean(axis=2)
            spread = arr.max(axis=2) - arr.min(axis=2)

            # Only clean mostly-monochrome scan crops; avoid disturbing real photos.
            mostly_monochrome = np.percentile(spread, 90) < 28
            mostly_light_bg = float(np.mean(gray > 205)) > 0.45
            if not (mostly_monochrome and mostly_light_bg):
                return rgb

            bg_mask = (gray >= 236) | ((gray >= 208) & (spread <= 22))
            cleaned = arr.copy()
            cleaned[bg_mask] = 255

            enhanced = Image.fromarray(cleaned, mode="RGB").convert("L")
            enhanced = ImageOps.autocontrast(enhanced, cutoff=1)
            enhanced = ImageEnhance.Contrast(enhanced).enhance(1.12)
            out = enhanced.convert("RGB")

            out_arr = np.array(out)
            out_arr[bg_mask] = 255
            return Image.fromarray(out_arr, mode="RGB")
        except Exception:
            return img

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
