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

**Coordinate System:**
- All bounding boxes use normalized coordinates on a 0–1000 scale.
- Format: [ymin, xmin, ymax, xmax]
- ymin=0 is the TOP of the image, ymax=1000 is the BOTTOM.
- xmin=0 is the LEFT edge, xmax=1000 is the RIGHT edge.

**Rules:**
1. Extract the full question text. Preserve any mathematical expressions as inline LaTeX wrapped in dollar signs (e.g. `$\int_0^1 x^2 dx$`).
   **IMPORTANT:** Do NOT include the original question number from the image (e.g. "18.", "01.", "1.") in the question text. Strip any leading question number. The system assigns its own numbers.

   **STRUCTURE PRESERVATION — CRITICAL:**
   Many exam questions have multi-part structure. You MUST preserve this structure using newline characters (`\n`) in the `question_text` string:
   - If the question has a context paragraph followed by sub-statements labeled (A), (B), (C) etc., put EACH sub-statement on its OWN line:
     `"Context paragraph text...\n(A) First statement...\n(B) Second statement...\n(C) Third statement...\nWhich of the above statements is/are correct?"`
   - If the question has multiple distinct paragraphs, separate them with `\n`.
   - If the question has a setup, then says "Consider the following statements:" followed by listed items, preserve each item on its own line.
   - Sub-statements like (A), (B), (C) or (i), (ii), (iii) or I, II, III should EACH start on a new line.
   - A follow-up question after sub-statements (e.g. "Which of the above...") should also start on a new line.
   - Do NOT flatten multi-part questions into a single paragraph. The structure matters for readability.

2. Extract all answer options (typically A–E or (1)–(5)). For EACH option:
   - If it is **text** (possibly with LaTeX): set `"type": "text"`, put content in `"text"`.
   - If it is **an image/diagram** (circuit, graph, sketch): set `"type": "image"`, leave `"text"` as a brief description.
   - You do NOT need to provide individual option bounding boxes (we handle that differently).

3. **CRITICAL — Options Section Bounding Box:**
   If ANY options are images/diagrams, you MUST provide an `"options_section"` object:
   - `"bbox"`: A SINGLE bounding box [ymin, xmin, ymax, xmax] that covers the ENTIRE options area (all option images together, including their labels like (1), (2), etc.)
     - Make this box GENEROUS — include some margin on all sides.
     - It should cover from the first option label to the last diagram edge.
   - `"grid"`: An array where each element is the number of options in that row.
     For example: if options are arranged as 3 on top, 2 on bottom → `[3, 2]`
     If all 5 in a single row → `[5]`
     If each on its own row → `[1, 1, 1, 1, 1]`
   If all options are text, omit `"options_section"` or set it to null.

4. **Figures/Diagrams — BOUNDING BOX ACCURACY IS CRITICAL:**
   Identify ALL embedded figures/diagrams WITHIN the question (NOT the option images).
   These appear between the question text and the options, or beside the question text.
   For each figure provide a bounding box `[ymin, xmin, ymax, xmax]` (0–1000 scale).

   **BOUNDING BOX RULES (figures AND options_section):**
   - The box MUST cover the COMPLETE visual content — every line, label, arrow, and annotation.
   - Add **at least 30 units of margin** on ALL sides beyond the visible content edges.
   - NEVER cut off any part of a diagram. If in doubt, make the box LARGER.
   - The box should NOT include question text or unrelated content above/below the figure.
   - For figures that sit beside question text, the box should tightly wrap ONLY the figure.
   - Double-check: Is every part of the diagram inside the box? Axes labels? Arrows? Legends?
   If there are no question figures (other than option images), return an empty list.

5. Return ONLY valid JSON — no markdown fences, no extra text.

**Output JSON schema:**
{
  "question_text": "string with inline $LaTeX$ if needed",
  "options": [
    {"label": "1", "type": "text", "text": "option text with $LaTeX$"},
    {"label": "2", "type": "image", "text": "brief description of diagram"}
  ],
  "options_section": {
    "bbox": [ymin, xmin, ymax, xmax],
    "grid": [3, 2]
  },
  "figures": [
    {"bbox": [ymin, xmin, ymax, xmax], "caption": "optional description"}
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

        # Load image for the API
        img = Image.open(image_path).convert("RGB")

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
                    max_output_tokens=16384,  # generous limit to avoid truncation
                ),
            )
        except Exception as exc:
            error_str = str(exc)
            # ── Network / DNS errors ──────────────────────────────
            if "getaddrinfo" in error_str or "Name or service not known" in error_str:
                raise RuntimeError(
                    "No internet connection.\n\n"
                    "Could not reach the Gemini API server.\n"
                    "Please check your network connection and try again."
                ) from exc
            if ("ConnectionError" in type(exc).__name__
                    or "TimeoutError" in type(exc).__name__
                    or "ConnectTimeout" in error_str
                    or "ConnectionRefused" in error_str
                    or "NewConnectionError" in error_str):
                raise RuntimeError(
                    "Network connection failed.\n\n"
                    "Could not connect to the Gemini API.\n"
                    "Please check your internet connection or firewall settings."
                ) from exc
            # ── API quota exhausted ───────────────────────────────
            if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str:
                raise RuntimeError(
                    "API quota exhausted. Your free-tier daily limit for "
                    f"'{self._model_name}' has been reached.\n\n"
                    "Options:\n"
                    "  1. Wait until tomorrow (quota resets daily)\n"
                    "  2. Switch to a different model in Settings\n"
                    "  3. Enable billing at https://aistudio.google.com/"
                ) from exc
            # ── Model not found ───────────────────────────────────
            if "404" in error_str or "NOT_FOUND" in error_str:
                raise RuntimeError(
                    f"Model '{self._model_name}' was not found.\n\n"
                    "Go to Settings and pick a valid model, e.g.:\n"
                    "  • gemini-2.0-flash\n"
                    "  • gemini-2.5-flash\n"
                    "  • gemini-1.5-flash"
                ) from exc
            # ── API key invalid ───────────────────────────────────
            if "401" in error_str or "403" in error_str or "API_KEY_INVALID" in error_str:
                raise RuntimeError(
                    "Invalid API key.\n\n"
                    "Your Gemini API key was rejected.\n"
                    "Please check your API key in Settings."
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
        # Strategy 1: Try raw parse
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Strategy 2: Strip markdown code fences
        cleaned = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
        cleaned = re.sub(r"```\s*$", "", cleaned, flags=re.MULTILINE)
        cleaned = cleaned.strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # Strategy 3: Extract first {...} block
        match = re.search(r'\{', cleaned)
        if match:
            start = match.start()
            depth = 0
            for i in range(start, len(cleaned)):
                if cleaned[i] == '{':
                    depth += 1
                elif cleaned[i] == '}':
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(cleaned[start:i + 1])
                        except json.JSONDecodeError:
                            break

        # Strategy 4: Repair truncated JSON — close unclosed brackets/braces
        if match:
            fragment = cleaned[match.start():]
            repaired = GeminiService._repair_truncated_json(fragment)
            if repaired is not None:
                logger.warning("Repaired truncated JSON response")
                return repaired

        logger.error("Failed to parse Gemini JSON from response:\n%s", text[:500])
        raise ValueError(
            f"Could not parse Gemini response as JSON:\n{text[:500]}"
        )

    @staticmethod
    def _repair_truncated_json(fragment: str) -> Optional[dict]:
        """Attempt to repair a truncated JSON string.

        When Gemini hits its token limit the response is cut off mid-JSON.
        This function:
          1. Removes the last (likely broken) value/token
          2. Closes all unclosed brackets, braces, and strings
          3. Tries to parse the result
        """
        # Strip trailing partial value (after last comma or opening bracket)
        # Find the last "safe" position: after a complete value
        s = fragment.rstrip()

        # Remove trailing partial token (cut back to last comma, [ or {)
        for end_char in (',', '[', '{', ':'):
            idx = s.rfind(end_char)
            if idx > 0:
                candidate = s[:idx]
                # Close all unclosed delimiters
                closed = GeminiService._close_json(candidate)
                try:
                    return json.loads(closed)
                except json.JSONDecodeError:
                    continue

        return None

    @staticmethod
    def _close_json(s: str) -> str:
        """Close all unclosed JSON delimiters (strings, arrays, objects)."""
        in_string = False
        escape = False
        stack: list[str] = []

        for ch in s:
            if escape:
                escape = False
                continue
            if ch == '\\' and in_string:
                escape = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch in ('{', '['):
                stack.append(ch)
            elif ch == '}' and stack and stack[-1] == '{':
                stack.pop()
            elif ch == ']' and stack and stack[-1] == '[':
                stack.pop()

        result = s
        if in_string:
            result += '"'
        # Close in reverse order
        for opener in reversed(stack):
            result += ']' if opener == '[' else '}'

        return result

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
        raw_text = cls._get_field(
            data,
            "question_text", "question", "text", "stem",
            "question_stem", "questionText", "content",
        )
        # Strip leading question number (e.g. "18.", "01.", "1.")
        q.text = re.sub(r'^\d+[\.\)\:]\s*', '', raw_text).strip()

        # Try multiple possible field names for options list
        options_raw = cls._get_list_field(
            data,
            "options", "choices", "answers", "answer_options",
            "answerOptions", "mcq_options",
        )

        # Map for converting numeric labels (1-5) to letters (A-E)
        LABEL_LETTERS = ["A", "B", "C", "D", "E", "F", "G", "H"]
        NUMERIC_TO_LETTER = {str(i + 1): LABEL_LETTERS[i] for i in range(len(LABEL_LETTERS))}

        has_image_options = False

        for idx, opt_data in enumerate(options_raw):
            if isinstance(opt_data, str):
                label = LABEL_LETTERS[idx] if idx < len(LABEL_LETTERS) else str(idx + 1)
                q.options.append(OptionItem(label=label, option_type=OptionType.TEXT, text=opt_data.strip()))
                continue

            if not isinstance(opt_data, dict):
                continue

            raw_label = str(opt_data.get("label", opt_data.get("letter", chr(65 + idx)))).strip().upper()
            label = NUMERIC_TO_LETTER.get(raw_label, raw_label)
            if label not in LABEL_LETTERS:
                label = LABEL_LETTERS[idx] if idx < len(LABEL_LETTERS) else raw_label

            opt_type_str = str(opt_data.get("type", "text")).strip().lower()
            opt_text = str(opt_data.get("text", opt_data.get("content", opt_data.get("value", "")))).strip()
            bbox_raw = opt_data.get("bbox", opt_data.get("bounding_box", opt_data.get("boundingBox")))

            opt_type = OptionType.IMAGE if opt_type_str == "image" else OptionType.TEXT
            bbox = BoundingBox.from_list(bbox_raw) if bbox_raw else None

            if opt_type == OptionType.IMAGE:
                has_image_options = True

            option = OptionItem(
                label=label,
                option_type=opt_type,
                text=opt_text,
                bbox=bbox,
            )
            q.options.append(option)

        # ── Parse options_section for grid-based splitting ──
        options_section = data.get("options_section")
        if options_section and isinstance(options_section, dict) and has_image_options:
            section_bbox_raw = options_section.get("bbox")
            grid_raw = options_section.get("grid", options_section.get("layout"))

            if section_bbox_raw and isinstance(section_bbox_raw, list) and len(section_bbox_raw) == 4:
                section_bbox = BoundingBox.from_list(section_bbox_raw)
                grid = grid_raw if isinstance(grid_raw, list) else None

                logger.info(
                    "Options section bbox: [%.0f,%.0f,%.0f,%.0f], grid: %s",
                    section_bbox.ymin, section_bbox.xmin,
                    section_bbox.ymax, section_bbox.xmax, grid,
                )

                # Store on the question for image_service to use
                q.raw_json["_options_section_bbox"] = section_bbox
                q.raw_json["_options_grid"] = grid
            else:
                logger.warning("options_section missing valid bbox: %s", options_section)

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
                logger.info(
                    "Figure bbox: [%.0f,%.0f,%.0f,%.0f] caption=%s",
                    bbox.ymin, bbox.xmin, bbox.ymax, bbox.xmax, caption
                )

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
