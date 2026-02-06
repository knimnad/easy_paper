"""
Gemini API wrapper service.

Sends an exam question image to Google Gemini Pro Vision and receives
structured JSON with question text, options, figures, and bounding boxes.

Uses the new google-genai SDK (google.genai).
"""

from __future__ import annotations

import json
import re
import logging
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import types
from PIL import Image

from models.question import (
    Question, OptionItem, OptionType, Figure, BoundingBox,
)

logger = logging.getLogger(__name__)

# ────────────────────────────────────────────────────────────────────
# Prompt sent to Gemini alongside the image
# ────────────────────────────────────────────────────────────────────

EXTRACTION_PROMPT = r"""You are an expert exam paper digitizer. Analyze the provided image of an exam question and extract its contents into structured JSON.

**Rules:**
1. Extract the full question text. Preserve any mathematical expressions as inline LaTeX wrapped in dollar signs (e.g. `$\int_0^1 x^2 dx$`).
2. Extract all answer options (typically A through E). Each option may be:
   - **Text** (possibly containing inline LaTeX) — set `"type": "text"` and put content in `"text"`.
   - **Image** (a diagram, sketch, graph, circuit, etc.) — set `"type": "image"` and provide a bounding box in `"bbox"` as `[ymin, xmin, ymax, xmax]` in normalized 0-1000 coordinates covering the option image region.
3. If the question contains embedded figures or diagrams (separate from the options), list them under `"figures"` with bounding boxes.
4. If there is no figure, return an empty list for `"figures"`.
5. Return ONLY valid JSON — no markdown fences, no explanation.

**Output JSON schema:**
{
  "question_text": "string with inline $LaTeX$ if needed",
  "options": [
    {
      "label": "A",
      "type": "text",
      "text": "option text with $LaTeX$",
      "bbox": null
    },
    {
      "label": "B",
      "type": "image",
      "text": "",
      "bbox": [ymin, xmin, ymax, xmax]
    }
  ],
  "figures": [
    {
      "bbox": [ymin, xmin, ymax, xmax],
      "caption": "optional description"
    }
  ]
}

Now analyze the image and return the JSON."""


class GeminiService:
    """Handles communication with the Google Gemini API via google-genai SDK."""

    def __init__(self, api_key: str, model_name: str = "gemini-2.5-flash"):
        self._api_key = api_key
        self._model_name = model_name
        self._client: Optional[genai.Client] = None
        self._configure()

    # ── Configuration ──────────────────────────────────────────────

    def _configure(self) -> None:
        """Configure the Gemini client with the API key."""
        if not self._api_key:
            logger.warning("Gemini API key is empty — calls will fail.")
            self._client = None
            return
        self._client = genai.Client(api_key=self._api_key)

    def update_api_key(self, api_key: str) -> None:
        """Update the API key at runtime (e.g. from settings dialog)."""
        self._api_key = api_key
        self._configure()

    def update_model(self, model_name: str) -> None:
        """Switch Gemini model at runtime."""
        self._model_name = model_name

    # ── Core extraction ────────────────────────────────────────────

    def extract_question(self, image_path: Path) -> Question:
        """
        Send an image to Gemini and parse the response into a Question.

        Args:
            image_path: Path to the scanned question image.

        Returns:
            A populated Question dataclass.

        Raises:
            RuntimeError: If the API key is missing or the call fails.
            ValueError: If the response cannot be parsed.
        """
        if self._client is None:
            raise RuntimeError(
                "Gemini is not configured. Please set your API key in Settings."
            )

        # Load image bytes for the API
        img = Image.open(image_path)

        logger.info("Sending image to Gemini (%s) …", self._model_name)

        # Build multimodal content: text prompt + image
        try:
            response = self._client.models.generate_content(
                model=self._model_name,
                contents=[
                    EXTRACTION_PROMPT,
                    img,
                ],
                config=types.GenerateContentConfig(
                    temperature=0.1,  # Low temp for structured output
                    max_output_tokens=4096,
                ),
            )
        except Exception as exc:
            error_str = str(exc)
            if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str:
                raise RuntimeError(
                    "API quota exhausted. Your free-tier daily limit for "
                    f"'{self._model_name}' has been reached.\n\n"
                    "Options:\n"
                    "  1. Wait until tomorrow (quota resets daily)\n"
                    "  2. Switch to a different model in Settings\n"
                    "  3. Enable billing at https://aistudio.google.com/"
                ) from exc
            if "404" in error_str or "NOT_FOUND" in error_str:
                raise RuntimeError(
                    f"Model '{self._model_name}' was not found.\n\n"
                    "Go to Settings and pick a valid model, e.g.:\n"
                    "  • gemini-2.0-flash\n"
                    "  • gemini-2.5-flash\n"
                    "  • gemini-1.5-flash"
                ) from exc
            raise

        raw_text = response.text.strip()
        logger.debug("Gemini raw response:\n%s", raw_text)

        # Parse JSON from response (strip markdown fences if present)
        data = self._parse_json(raw_text)

        # Build Question object
        return self._build_question(data, image_path)

    # ── Parsing helpers ────────────────────────────────────────────

    @staticmethod
    def _parse_json(text: str) -> dict:
        """Extract and parse JSON from Gemini's response text."""
        # Strip markdown code fences if Gemini wrapped the output
        cleaned = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
        cleaned = re.sub(r"```\s*$", "", cleaned, flags=re.MULTILINE)
        cleaned = cleaned.strip()

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as exc:
            logger.error("Failed to parse Gemini JSON: %s", exc)
            raise ValueError(
                f"Could not parse Gemini response as JSON:\n{text[:500]}"
            ) from exc

    @staticmethod
    def _get_field(data: dict, *keys: str, default="") -> str:
        """Try multiple possible field names, return the first non-empty match."""
        for key in keys:
            val = data.get(key)
            if val and isinstance(val, str) and val.strip():
                return val.strip()
        return default

    @staticmethod
    def _get_list_field(data: dict, *keys: str) -> list:
        """Try multiple possible field names for a list field."""
        for key in keys:
            val = data.get(key)
            if val and isinstance(val, list):
                return val
        return []

    @classmethod
    def _build_question(cls, data: dict, image_path: Path) -> Question:
        """Convert parsed JSON dict into a Question model."""
        q = Question()
        q.source_image_path = image_path
        q.raw_json = data

        logger.info("Parsed JSON keys: %s", list(data.keys()))

        # Try multiple possible field names for question text
        q.text = cls._get_field(
            data,
            "question_text", "question", "text", "stem",
            "question_stem", "questionText", "content",
        )

        # Try multiple possible field names for options list
        options_raw = cls._get_list_field(
            data,
            "options", "choices", "answers", "answer_options",
            "answerOptions", "mcq_options",
        )

        # Map for converting numeric labels (1-5) to letters (A-E)
        LABEL_LETTERS = ["A", "B", "C", "D", "E", "F", "G", "H"]
        NUMERIC_TO_LETTER = {str(i + 1): LABEL_LETTERS[i] for i in range(len(LABEL_LETTERS))}

        for idx, opt_data in enumerate(options_raw):
            if isinstance(opt_data, str):
                # Simple string option — assign label from index
                label = LABEL_LETTERS[idx] if idx < len(LABEL_LETTERS) else str(idx + 1)
                q.options.append(OptionItem(label=label, option_type=OptionType.TEXT, text=opt_data.strip()))
                continue

            if not isinstance(opt_data, dict):
                continue

            raw_label = str(opt_data.get("label", opt_data.get("letter", chr(65 + idx)))).strip().upper()
            # Convert numeric labels like "1","2","3" to "A","B","C"
            label = NUMERIC_TO_LETTER.get(raw_label, raw_label)
            # If label is still not a letter, use index-based fallback
            if label not in LABEL_LETTERS:
                label = LABEL_LETTERS[idx] if idx < len(LABEL_LETTERS) else raw_label

            opt_type_str = str(opt_data.get("type", "text")).strip().lower()
            opt_text = str(opt_data.get("text", opt_data.get("content", opt_data.get("value", "")))).strip()
            bbox_raw = opt_data.get("bbox", opt_data.get("bounding_box", opt_data.get("boundingBox")))

            opt_type = OptionType.IMAGE if opt_type_str == "image" else OptionType.TEXT
            bbox = BoundingBox.from_list(bbox_raw) if bbox_raw else None

            option = OptionItem(
                label=label,
                option_type=opt_type,
                text=opt_text,
                bbox=bbox,
            )
            q.options.append(option)

        # Figures
        figures_raw = cls._get_list_field(data, "figures", "diagrams", "images", "embedded_figures")
        for fig_data in figures_raw:
            if not isinstance(fig_data, dict):
                continue
            bbox_raw = fig_data.get("bbox", fig_data.get("bounding_box", fig_data.get("boundingBox")))
            if bbox_raw:
                bbox = BoundingBox.from_list(bbox_raw)
                caption = fig_data.get("caption", fig_data.get("description", ""))
                q.figures.append(Figure(bbox=bbox, caption=caption))

        # Validation: warn if extraction looks empty
        if not q.text and not q.options:
            logger.warning(
                "Extraction produced empty question! Raw JSON:\n%s",
                json.dumps(data, indent=2, ensure_ascii=False)[:2000],
            )
            raise ValueError(
                "Gemini returned JSON but the question text and options are empty.\n\n"
                "This usually means the model returned an unexpected format.\n\n"
                f"Raw response keys: {list(data.keys())}\n\n"
                f"Raw JSON (first 800 chars):\n{json.dumps(data, indent=2, ensure_ascii=False)[:800]}"
            )

        return q
