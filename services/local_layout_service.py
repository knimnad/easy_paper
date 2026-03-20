"""
Local layout + OCR service for region extraction.

Default backend is lightweight: LayoutDetection + PaddleOCR mobile models.
Optional backend: PP-StructureV3 (set EASY_PAPER_LAYOUT_BACKEND=pp_structure).

This service is best-effort and optional:
- If local models are unavailable or inference fails, caller falls back.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import ctypes
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from models.question import OptionType, Question

logger = logging.getLogger(__name__)

_OPTION_MARKER_RE = re.compile(r"^\s*[\(\[]?(?:\d{1,2}|[A-Ha-h])[\)\].:]")
_VISUAL_LABEL_HINTS = ("image", "figure", "chart", "table", "diagram", "pic")


_DLL_DIR_HANDLES: list[object] = []
_DLL_DIRS_INITIALIZED = False


@dataclass
class LocalLayoutRegions:
    """Local region boxes in pixel coordinates (left, top, right, bottom)."""

    figure_boxes: list[tuple[int, int, int, int]]
    option_boxes: list[tuple[int, int, int, int]]


class LocalLayoutService:
    """Detect figure and option-image regions using a local layout model."""

    def __init__(self, lang: str = "en"):
        self._lang = lang
        self._pipeline = None
        self._layout_detector = None
        self._ocr_pipeline = None
        self._init_attempted = False
        self._lite_init_attempted = False
        backend = os.environ.get("EASY_PAPER_LAYOUT_BACKEND", "lite").strip().lower()
        self._backend = backend if backend in {"lite", "pp_structure"} else "lite"

    def detect_regions(
        self,
        question: Question,
        img_w: int,
        img_h: int,
    ) -> Optional[LocalLayoutRegions]:
        """Return local region candidates for figures and image-options.

        Returns None if PaddleOCR is unavailable or no suitable regions were
        detected. This allows callers to keep existing fallback behavior.
        """
        if question.source_image_path is None:
            return None

        figure_count = len(question.figures)
        image_option_count = len(
            [o for o in question.options if o.option_type == OptionType.IMAGE]
        )

        data = self._predict_layout_data(question.source_image_path)
        if not data:
            return self._fallback_regions(
                question.source_image_path,
                img_w,
                img_h,
                figure_count,
                image_option_count,
            )

        option_start_y = self._infer_option_start_y(data, img_w, img_h)

        visual_boxes = self._extract_visual_boxes(data, img_w, img_h)
        graphic_mask = self._build_graphic_mask(
            question.source_image_path,
            data,
            img_w,
            img_h,
            option_start_y,
        )
        pixel_boxes = (
            self._extract_graphic_components(graphic_mask, img_w, img_h)
            if graphic_mask is not None
            else []
)

        # Filter out visual boxes that are mostly empty/blank.
        if graphic_mask is not None and visual_boxes:
            filtered_visual: list[tuple[int, int, int, int]] = []
            for box in visual_boxes:
                dark_px = self._box_graphic_score(graphic_mask, box)
                box_area = max(1, (box[2] - box[0]) * (box[3] - box[1]))
                min_dark = max(100, int(box_area * 0.002))
                if dark_px >= min_dark:
                    filtered_visual.append(box)
            if filtered_visual:
                visual_boxes = filtered_visual

        if not visual_boxes and not pixel_boxes:
            return self._fallback_regions(
                question.source_image_path,
                img_w,
                img_h,
                figure_count,
                image_option_count,
            )

        ordered = sorted(visual_boxes, key=lambda b: (b[1], b[0]))
        pixel_ordered = sorted(pixel_boxes, key=lambda b: (b[1], b[0]))

        # Partition by inferred options-start line when available.
        if option_start_y is not None:
            split_margin = int(img_h * 0.02)
            split_y = max(0, option_start_y - split_margin)
            primary_option = [b for b in ordered if b[1] >= split_y]
            primary_figure = [b for b in ordered if b not in primary_option]
            pixel_primary_figure = [b for b in pixel_ordered if b[1] < split_y]
        else:
            primary_option = []
            primary_figure = ordered
            pixel_primary_figure = pixel_ordered

        figure_primary = self._merge_boxes(primary_figure, pixel_primary_figure)
        figure_fallback = self._merge_boxes(ordered, pixel_ordered)

        used: set[tuple[int, int, int, int]] = set()
        if figure_count > 0:
            figures = self._pick_boxes(
                primary=figure_primary,
                fallback=figure_fallback,
                count=figure_count,
                used=used,
            )
        else:
            # When LLM omits `figures`, still pick one strong local figure box.
            auto_candidates = figure_primary if figure_primary else figure_fallback
            if option_start_y is not None:
                auto_candidates = [b for b in auto_candidates if b[1] < option_start_y]
            if auto_candidates:
                best = max(
                    auto_candidates,
                    key=lambda b: (b[2] - b[0]) * (b[3] - b[1]),
                )
                figures = [best]
                used.add(best)
            else:
                figures = []

        option_fallback = [b for b in reversed(ordered) if b not in used]
        options = self._pick_boxes(
            primary=primary_option,
            fallback=option_fallback,
            count=image_option_count,
            used=used,
        )
        options.sort(key=lambda b: (b[1], b[0]))

        if not figures and not options:
            return None

        return LocalLayoutRegions(figure_boxes=figures, option_boxes=options)

    @staticmethod
    def _fallback_regions(
        image_path: Path,
        img_w: int,
        img_h: int,
        figure_count: int,
        image_option_count: int,
    ) -> Optional[LocalLayoutRegions]:
        """Best-effort OpenCV fallback when Paddle layout inference fails."""
        try:
            import cv2
        except Exception:
            return None

        gray = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            return None
        if gray.shape[1] != img_w or gray.shape[0] != img_h:
            gray = cv2.resize(gray, (img_w, img_h), interpolation=cv2.INTER_AREA)

        _, ink = cv2.threshold(gray, 225, 255, cv2.THRESH_BINARY_INV)
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        merged = cv2.dilate(ink, np.ones((3, 3), np.uint8), iterations=1)

        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)

        min_area = max(1800, int(img_w * img_h * 0.0015))
        min_w = max(28, int(img_w * 0.08))
        min_h = max(28, int(img_h * 0.08))

        ranked: list[tuple[float, tuple[int, int, int, int]]] = []
        for i in range(1, num_labels):
            x, y, w, h, area = stats[i].tolist()
            if area < min_area or w < min_w or h < min_h:
                continue
            if y > int(img_h * 0.86):
                continue
            if w > int(img_w * 0.95) and h < int(img_h * 0.08):
                continue

            box_area = max(1, w * h)
            fill_ratio = area / box_area
            if fill_ratio > 0.75:
                continue

            score = box_area * (1.0 - min(fill_ratio, 0.7))
            ranked.append((score, (x, y, x + w, y + h)))

        if not ranked:
            return None

        ranked.sort(key=lambda item: item[0], reverse=True)
        deduped: list[tuple[int, int, int, int]] = []
        seen = set()
        for _, box in ranked:
            key = (round(box[0] / 4), round(box[1] / 4), round(box[2] / 4), round(box[3] / 4))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(box)

        if not deduped:
            return None

        fig_needed = figure_count if figure_count > 0 else 1
        figures = deduped[:fig_needed]

        options: list[tuple[int, int, int, int]] = []
        if image_option_count > 0:
            remaining = [b for b in deduped if b not in figures]
            remaining.sort(key=lambda b: (b[1], b[0]))
            options = remaining[-image_option_count:]

        logger.warning(
            "Using OpenCV fallback for layout detection (Paddle unavailable/inference failed)."
        )

        if not figures and not options:
            return None
        return LocalLayoutRegions(figure_boxes=figures, option_boxes=options)

    @staticmethod
    def _ensure_windows_dll_paths() -> None:
        """Ensure native runtime DLL locations are visible on Windows."""
        global _DLL_DIRS_INITIALIZED
        if _DLL_DIRS_INITIALIZED:
            return
        _DLL_DIRS_INITIALIZED = True

        if os.name != "nt" or not hasattr(os, "add_dll_directory"):
            return

        candidates = [
            Path(sys.executable).resolve().parent,
            Path(sys.prefix).resolve() / "Lib" / "site-packages" / "PyQt6" / "Qt6" / "bin",
            Path(sys.prefix).resolve() / "Lib" / "site-packages" / "sklearn" / ".libs",
            Path(sys.prefix).resolve() / "Lib" / "site-packages" / "paddle" / "libs",
        ]

        for cand in candidates:
            try:
                if cand.exists():
                    h = os.add_dll_directory(str(cand))
                    _DLL_DIR_HANDLES.append(h)
            except Exception:
                continue

        # Preload critical VC/OpenMP runtimes so transitive DLL resolution works.
        runtime_names = ("vcomp140.dll", "msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
        for name in runtime_names:
            for cand in candidates:
                dll_path = cand / name
                if not dll_path.exists():
                    continue
                try:
                    ctypes.CDLL(str(dll_path))
                    break
                except Exception:
                    continue

    def _predict_layout_data(self, image_path: Path) -> Optional[dict]:
        """Run the configured local backend and normalize its output shape."""
        if self._backend == "pp_structure":
            pipeline = self._get_pipeline()
            if pipeline is None:
                return None
            return self._predict_to_dict(pipeline, image_path)

        models = self._get_lite_models()
        if models is None:
            return None

        layout_detector, ocr_pipeline = models
        return self._predict_lite_to_dict(layout_detector, ocr_pipeline, image_path)

    def _get_lite_models(self):
        """Initialize lightweight local models (no chart/table stack)."""
        if self._lite_init_attempted:
            if self._layout_detector is None or self._ocr_pipeline is None:
                return None
            return (self._layout_detector, self._ocr_pipeline)

        self._lite_init_attempted = True

        try:
            self._ensure_windows_dll_paths()
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
            os.environ.setdefault("FLAGS_use_mkldnn", "0")
            from paddleocr import LayoutDetection, PaddleOCR

            self._layout_detector = LayoutDetection()

            ocr_kwargs = {
                "use_doc_orientation_classify": False,
                "use_doc_unwarping": False,
                "use_textline_orientation": False,
            }
            if self._lang.lower().startswith("en"):
                ocr_kwargs.update(
                    text_detection_model_name="PP-OCRv5_mobile_det",
                    text_recognition_model_name="en_PP-OCRv5_mobile_rec",
                )
            else:
                ocr_kwargs["lang"] = self._lang

            self._ocr_pipeline = PaddleOCR(**ocr_kwargs)
            logger.info(
                "Local layout enabled: lightweight backend (LayoutDetection + PaddleOCR mobile)."
            )
            return (self._layout_detector, self._ocr_pipeline)
        except Exception as exc:
            logger.warning(
                "Lightweight local layout backend unavailable. Falling back to OpenCV regions. Error: %s",
                exc,
            )
            self._layout_detector = None
            self._ocr_pipeline = None
            return None

    def _predict_lite_to_dict(self, layout_detector, ocr_pipeline, image_path: Path) -> Optional[dict]:
        """Predict with lightweight models and map to PP-Structure-like keys."""
        try:
            layout_raw = layout_detector.predict(str(image_path))
            ocr_raw = ocr_pipeline.predict(str(image_path))
        except Exception as exc:
            logger.warning("Lightweight local layout inference failed: %s", exc)
            return None

        layout_res = self._result_to_dict(self._first_result(layout_raw)) or {}
        ocr_res = self._result_to_dict(self._first_result(ocr_raw)) or {}

        labels: list[str] = []
        polys: list = []
        for item in layout_res.get("boxes", []) or []:
            if not isinstance(item, dict):
                continue
            coord = item.get("coordinate") or item.get("bbox") or item.get("poly")
            if coord is None:
                continue
            label = item.get("label") or item.get("cls_name") or ""
            labels.append(str(label))
            polys.append(coord)

        rec_texts = ocr_res.get("rec_texts", []) or []
        rec_polys = ocr_res.get("rec_polys", []) or ocr_res.get("dt_polys", []) or []

        if not labels and not rec_texts and not rec_polys:
            return None

        return {
            "parsing_res_list": [],
            "layout_det_res": {
                "labels": labels,
                "dt_polys": polys,
            },
            "overall_ocr_res": {
                "rec_texts": rec_texts,
                "rec_polys": rec_polys,
            },
        }

    def _get_pipeline(self):
        if self._init_attempted:
            return self._pipeline
        self._init_attempted = True

        try:
            self._ensure_windows_dll_paths()
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
            os.environ.setdefault("FLAGS_use_mkldnn", "0")
            from paddleocr import PPStructureV3

            # Keep this focused on layout + OCR; heavy modules are disabled
            # at predict-time as an extra safeguard.
            self._pipeline = PPStructureV3(
                lang=self._lang,
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=False,
                use_table_recognition=False,
                use_formula_recognition=False,
                use_chart_recognition=False,
                use_seal_recognition=False,
            )
            logger.info("Local layout enabled: PP-StructureV3")
            return self._pipeline
        except Exception as exc:
            logger.warning(
                "PP-StructureV3 unavailable. Falling back to OpenCV regions. "
                "Install compatible dependencies (paddleocr, paddlepaddle, langchain<0.3). Error: %s",
                exc,
            )
            self._pipeline = None
            return None

    def _predict_to_dict(self, pipeline, image_path: Path) -> Optional[dict]:
        try:
            # PP-StructureV3 supports these switches at predict-time.
            raw = pipeline.predict(
                input=str(image_path),
                use_table_recognition=False,
                use_formula_recognition=False,
                use_chart_recognition=False,
                use_seal_recognition=False,
            )
        except TypeError:
            # Compatibility fallback for older signatures.
            raw = pipeline.predict(str(image_path))
        except Exception as exc:
            logger.warning("Local layout inference failed: %s", exc)
            return None

        result = self._first_result(raw)
        return self._result_to_dict(result)

    @staticmethod
    def _first_result(raw):
        if raw is None:
            return None
        if isinstance(raw, dict):
            return raw
        if hasattr(raw, "json"):
            return raw
        if isinstance(raw, (list, tuple)):
            return raw[0] if raw else None
        if isinstance(raw, Iterable) and not isinstance(raw, (str, bytes)):
            return next(iter(raw), None)
        return raw

    @staticmethod
    def _result_to_dict(result) -> Optional[dict]:
        if result is None:
            return None

        # Prefer canonical JSON payload from Paddle result objects.
        json_payload = getattr(result, "json", None)
        if callable(json_payload):
            try:
                json_payload = json_payload()
            except Exception:
                json_payload = None

        if json_payload is not None:
            if isinstance(json_payload, dict):
                if isinstance(json_payload.get("res"), dict):
                    return json_payload["res"]
                return json_payload
            if isinstance(json_payload, str):
                try:
                    payload = json.loads(json_payload)
                except json.JSONDecodeError:
                    payload = None
                if isinstance(payload, dict) and isinstance(payload.get("res"), dict):
                    return payload["res"]
                if isinstance(payload, dict):
                    return payload

        if isinstance(result, dict):
            if isinstance(result.get("res"), dict):
                return result["res"]
            return result

        if isinstance(result, str):
            try:
                payload = json.loads(result)
            except json.JSONDecodeError:
                return None
            if isinstance(payload, dict) and isinstance(payload.get("res"), dict):
                return payload["res"]
            if isinstance(payload, dict):
                return payload
            return None

        return None

    @staticmethod
    def _extract_visual_boxes(
        data: dict,
        img_w: int,
        img_h: int,
    ) -> list[tuple[int, int, int, int]]:
        boxes: list[tuple[int, int, int, int]] = []
        min_area = max(600, int(img_w * img_h * 0.002))

        # Preferred source in PP-StructureV3 output.
        for item in data.get("parsing_res_list", []) or []:
            if not isinstance(item, dict):
                continue
            label = str(item.get("block_label", "")).lower()
            if not any(k in label for k in _VISUAL_LABEL_HINTS):
                continue
            box = LocalLayoutService._to_xyxy(item.get("block_bbox"), img_w, img_h)
            if box is None:
                continue
            if (box[2] - box[0]) * (box[3] - box[1]) < min_area:
                continue
            boxes.append(box)

        # Fallback source: layout detector result.
        if not boxes:
            layout = data.get("layout_det_res", {}) or {}
            labels = layout.get("labels", []) or []
            polys = layout.get("dt_polys", []) or []
            for label, poly in zip(labels, polys):
                label_s = str(label).lower()
                if not any(k in label_s for k in _VISUAL_LABEL_HINTS):
                    continue
                box = LocalLayoutService._to_xyxy(poly, img_w, img_h)
                if box is None:
                    continue
                if (box[2] - box[0]) * (box[3] - box[1]) < min_area:
                    continue
                boxes.append(box)

        # Deduplicate near-identical boxes.
        unique: list[tuple[int, int, int, int]] = []
        seen = set()
        for b in boxes:
            key = (round(b[0] / 4), round(b[1] / 4), round(b[2] / 4), round(b[3] / 4))
            if key not in seen:
                seen.add(key)
                unique.append(b)
        return unique

    @staticmethod
    def _infer_option_start_y(data: dict, img_w: int, img_h: int) -> Optional[int]:
        overall = data.get("overall_ocr_res", {}) or {}
        rec_texts = overall.get("rec_texts", []) or []
        rec_polys = overall.get("rec_polys", []) or overall.get("dt_polys", []) or []

        marker_tops: list[int] = []
        for txt, poly in zip(rec_texts, rec_polys):
            if not isinstance(txt, str):
                continue
            if not _OPTION_MARKER_RE.match(txt):
                continue
            box = LocalLayoutService._to_xyxy(poly, img_w, img_h)
            if box is not None:
                marker_tops.append(box[1])

        if not marker_tops:
            return None

        # Ignore very top markers (question number like "1.").
        lower_markers = [y for y in marker_tops if y > int(img_h * 0.18)]
        if len(lower_markers) >= 2:
            return min(lower_markers)
        if len(lower_markers) == 1:
            return lower_markers[0]

        # If only top markers are found, it is not reliable for split.
        return None

    @staticmethod
    def _merge_boxes(
        primary: list[tuple[int, int, int, int]],
        secondary: list[tuple[int, int, int, int]],
    ) -> list[tuple[int, int, int, int]]:
        merged: list[tuple[int, int, int, int]] = []
        seen = set()
        for b in [*primary, *secondary]:
            key = (round(b[0] / 4), round(b[1] / 4), round(b[2] / 4), round(b[3] / 4))
            if key in seen:
                continue
            seen.add(key)
            merged.append(b)
        return merged

    @staticmethod
    def _build_graphic_mask(
        image_path: Path,
        data: dict,
        img_w: int,
        img_h: int,
        option_start_y: Optional[int],
    ) -> Optional[np.ndarray]:
        try:
            import cv2
        except Exception:
            return None

        gray = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            return None
        if gray.shape[1] != img_w or gray.shape[0] != img_h:
            gray = cv2.resize(gray, (img_w, img_h), interpolation=cv2.INTER_AREA)

        # Keep dark/ink-like pixels.
        _, mask = cv2.threshold(gray, 235, 255, cv2.THRESH_BINARY_INV)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))

        # Ignore the options area when we can infer where options start.
        if option_start_y is not None:
            y = int(max(0, min(img_h, option_start_y)))
            mask[y:, :] = 0

        # Remove OCR text regions so line-art/diagrams dominate.
        text_mask = np.zeros_like(mask)
        overall = data.get("overall_ocr_res", {}) or {}
        rec_polys = overall.get("rec_polys", []) or overall.get("dt_polys", []) or []
        for poly in rec_polys:
            box = LocalLayoutService._to_xyxy(poly, img_w, img_h)
            if box is None:
                continue
            x1, y1, x2, y2 = box
            pad = 2
            x1 = max(0, x1 - pad)
            y1 = max(0, y1 - pad)
            x2 = min(img_w - 1, x2 + pad)
            y2 = min(img_h - 1, y2 + pad)
            cv2.rectangle(text_mask, (x1, y1), (x2, y2), 255, -1)

        if np.any(text_mask):
            text_mask = cv2.dilate(text_mask, np.ones((5, 5), np.uint8), iterations=1)
            mask[text_mask > 0] = 0

        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        return mask

    @staticmethod
    def _extract_graphic_components(
        mask: np.ndarray,
        img_w: int,
        img_h: int,
    ) -> list[tuple[int, int, int, int]]:
        if mask is None or mask.size == 0:
            return []

        try:
            import cv2
        except Exception:
            return []

        work = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=1)
        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(work, connectivity=8)

        min_area = max(900, int(img_w * img_h * 0.0012))
        min_w = max(24, int(img_w * 0.04))
        min_h = max(24, int(img_h * 0.04))

        boxes: list[tuple[int, int, int, int]] = []
        for i in range(1, num_labels):
            x, y, w, h, area = stats[i].tolist()
            if area < min_area:
                continue
            if w < min_w or h < min_h:
                continue
            # Skip very thin horizontal rules.
            if w > int(img_w * 0.7) and h < int(img_h * 0.06):
                continue
            boxes.append((x, y, x + w, y + h))

        boxes.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
        unique: list[tuple[int, int, int, int]] = []
        seen = set()
        for b in boxes:
            key = (round(b[0] / 4), round(b[1] / 4), round(b[2] / 4), round(b[3] / 4))
            if key in seen:
                continue
            seen.add(key)
            unique.append(b)
        return unique

    @staticmethod
    def _box_graphic_score(mask: np.ndarray, box: tuple[int, int, int, int]) -> int:
        if mask is None or mask.size == 0:
            return 0
        x1, y1, x2, y2 = box
        x1 = max(0, min(mask.shape[1], x1))
        x2 = max(0, min(mask.shape[1], x2))
        y1 = max(0, min(mask.shape[0], y1))
        y2 = max(0, min(mask.shape[0], y2))
        if x2 <= x1 or y2 <= y1:
            return 0
        crop = mask[y1:y2, x1:x2]
        return int(np.count_nonzero(crop))

    @staticmethod
    def _pick_boxes(
        primary: list[tuple[int, int, int, int]],
        fallback: list[tuple[int, int, int, int]],
        count: int,
        used: set[tuple[int, int, int, int]],
    ) -> list[tuple[int, int, int, int]]:
        if count <= 0:
            return []

        picked: list[tuple[int, int, int, int]] = []
        for seq in (primary, fallback):
            for box in seq:
                if box in used or box in picked:
                    continue
                picked.append(box)
                used.add(box)
                if len(picked) >= count:
                    return picked
        return picked

    @staticmethod
    def _to_xyxy(
        value,
        img_w: int,
        img_h: int,
    ) -> Optional[tuple[int, int, int, int]]:
        if value is None:
            return None

        try:
            arr = np.asarray(value, dtype=float)
        except Exception:
            return None

        if arr.size == 0:
            return None

        if arr.ndim == 1 and arr.size == 4:
            x1, y1, x2, y2 = arr.tolist()
            xs = [x1, x2]
            ys = [y1, y2]
        elif arr.ndim == 1 and arr.size >= 8 and arr.size % 2 == 0:
            pts = arr.reshape(-1, 2)
            xs = pts[:, 0].tolist()
            ys = pts[:, 1].tolist()
        elif arr.ndim == 2 and arr.shape[1] == 2:
            xs = arr[:, 0].tolist()
            ys = arr[:, 1].tolist()
        else:
            return None

        left = int(max(0, min(xs)))
        right = int(min(img_w, max(xs)))
        top = int(max(0, min(ys)))
        bottom = int(min(img_h, max(ys)))

        if right - left < 2 or bottom - top < 2:
            return None

        return (left, top, right, bottom)


