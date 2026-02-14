"""
Abstract base class for LLM-based question extraction services.

Contains the shared extraction prompt, JSON parsing/repair helpers,
and the Question-building logic that both GeminiService and GroqService
reuse identically.
"""

from __future__ import annotations

import json
import re
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from PIL import Image

from models.question import (
    Question, OptionItem, OptionType, Figure, BoundingBox,
)

logger = logging.getLogger(__name__)

# ────────────────────────────────────────────────────────────────────
# Prompt sent to the LLM alongside the image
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

CONCISE_SUFFIX = (
    "\n\nIMPORTANT: Keep your response concise. "
    "Use short LaTeX expressions. "
    "Do NOT include figure captions or descriptions if not essential. "
    "Return ONLY the JSON, no markdown fences."
)


class LLMService(ABC):
    """Abstract base for LLM-backed question extraction services.

    Subclasses must implement ``_call_llm`` and ``provider_name``.
    Everything else (prompt, retry logic, JSON parsing, Question building)
    is shared.
    """

    def __init__(self, api_key: str, model_name: str):
        self._api_key = api_key
        self._model_name = model_name

    # ── Public interface ──────────────────────────────────────────

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable name, e.g. 'Gemini' or 'Groq'."""
        ...

    @abstractmethod
    def _call_llm(
        self, img: Image.Image, concise: bool = False,
    ) -> tuple[str, int, int]:
        """Send the image + prompt to the provider.

        Args:
            img: PIL Image (RGB).
            concise: If True, append the concise suffix to the prompt.

        Returns:
            (raw_text, input_tokens, output_tokens)
        """
        ...

    def update_model(self, model_name: str) -> None:
        """Switch model at runtime."""
        self._model_name = model_name

    # ── Core extraction (shared) ──────────────────────────────────

    def extract_question(self, image_path: Path) -> Question:
        """Send an image to the LLM and parse the response into a Question.

        Raises:
            RuntimeError: If the provider is not configured.
            ValueError:   If the response cannot be parsed as JSON.
        """
        self._ensure_configured()

        img = Image.open(image_path).convert("RGB")
        img_w, img_h = img.size

        # ── Logging: start ────────────────────────────────────────
        logger.info("=" * 60)
        logger.info("EXTRACTION START  [%s]", self.provider_name)
        logger.info("  Input image : %s (%dx%d)", image_path.name, img_w, img_h)
        logger.info("  Model       : %s", self._model_name)
        logger.info("  Step 1/4    : Sending image to %s …", self.provider_name)

        attempts = 0
        total_input_tokens = 0
        total_output_tokens = 0
        truncated = False
        retried = False

        # ── Call LLM ──────────────────────────────────────────────
        attempts += 1
        raw_text, in_tok, out_tok = self._call_llm(img)
        total_input_tokens += in_tok
        total_output_tokens += out_tok
        logger.info(
            "  Attempt %d   : input_tokens=%d  output_tokens=%d  len=%d",
            attempts, in_tok, out_tok, len(raw_text),
        )

        # If truncated, retry once with concise prompt
        stripped = raw_text.rstrip().rstrip("`")
        if stripped and stripped[-1] not in ("}", "]"):
            truncated = True
            retried = True
            logger.warning(
                "  Response appears truncated — retrying with concise prompt"
            )
            attempts += 1
            retry_text, in_tok2, out_tok2 = self._call_llm(img, concise=True)
            total_input_tokens += in_tok2
            total_output_tokens += out_tok2
            logger.info(
                "  Attempt %d   : input_tokens=%d  output_tokens=%d  len=%d",
                attempts, in_tok2, out_tok2, len(retry_text),
            )
            if retry_text:
                retry_stripped = retry_text.rstrip().rstrip("`")
                if retry_stripped and retry_stripped[-1] in ("}", "]"):
                    raw_text = retry_text
                    truncated = False
                elif len(retry_text) > len(raw_text):
                    raw_text = retry_text

        logger.info("  Step 2/4    : Parsing JSON response …")
        logger.debug("  LLM raw output:\n%s", raw_text)

        # Parse JSON
        json_repaired = False
        try:
            data = self._parse_json(raw_text)
        except ValueError:
            json_repaired = True
            raise
        logger.info("  Step 2/4    : JSON parsed OK (repaired=%s)", json_repaired)

        # Build Question
        logger.info("  Step 3/4    : Building Question object …")
        question = self._build_question(data, image_path)

        # ── Logging: summary ─────────────────────────────────────
        n_opts = len(question.options)
        n_figs = len(question.figures)
        img_opts = sum(
            1 for o in question.options if o.option_type.value == "image"
        )
        txt_opts = n_opts - img_opts
        has_fracs = "$" in question.text and "frac" in question.text

        logger.info("  Step 4/4    : Extraction complete")
        logger.info("-" * 60)
        logger.info("  SUMMARY")
        logger.info(
            "    Provider       : %s", self.provider_name,
        )
        logger.info(
            "    Attempts       : %d (retried=%s, truncated=%s)",
            attempts, retried, truncated,
        )
        logger.info(
            "    Tokens         : input=%d  output=%d  total=%d",
            total_input_tokens, total_output_tokens,
            total_input_tokens + total_output_tokens,
        )
        logger.info(
            "    Question       : Q%d — %d chars",
            question.number, len(question.text),
        )
        logger.info(
            "    Options        : %d total (%d text, %d image)",
            n_opts, txt_opts, img_opts,
        )
        logger.info("    Figures        : %d", n_figs)
        logger.info(
            "    Has fractions  : %s (hybrid image rendering)", has_fracs,
        )
        logger.info(
            "    Rendering mode : %s",
            "hybrid (typed + fraction images)" if has_fracs
            else "typed text only",
        )
        logger.info(
            "    Process flow   : Image → LLM → JSON parse → "
            "Build question → Crop %d figure(s) + %d option image(s)"
            " → Preview",
            n_figs, img_opts,
        )
        logger.info("=" * 60)

        return question

    # ── Configuration guard ───────────────────────────────────────

    @abstractmethod
    def _ensure_configured(self) -> None:
        """Raise RuntimeError if the provider is not ready (e.g. no key)."""
        ...

    # ── JSON parsing helpers (shared) ─────────────────────────────

    @staticmethod
    def _parse_json(text: str) -> dict:
        """Extract and parse JSON from an LLM response."""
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
        match = re.search(r"\{", cleaned)
        if match:
            start = match.start()
            depth = 0
            for i in range(start, len(cleaned)):
                if cleaned[i] == "{":
                    depth += 1
                elif cleaned[i] == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(cleaned[start : i + 1])
                        except json.JSONDecodeError:
                            break

        # Strategy 4: Repair truncated JSON
        if match:
            fragment = cleaned[match.start() :]
            repaired = LLMService._repair_truncated_json(fragment)
            if repaired is not None:
                logger.warning("Repaired truncated JSON response")
                return repaired

        logger.error(
            "Failed to parse LLM JSON from response:\n%s", text[:500]
        )
        raise ValueError(
            f"Could not parse LLM response as JSON:\n{text[:500]}"
        )

    @staticmethod
    def _repair_truncated_json(fragment: str) -> Optional[dict]:
        """Attempt to repair a truncated JSON string.

        Finds ALL structurally safe truncation points and tries them
        from latest to earliest, preserving as much data as possible.
        """
        s = fragment.rstrip()
        if not s:
            return None

        safe_positions: list[int] = []
        in_string = False
        escape = False

        for i, ch in enumerate(s):
            if escape:
                escape = False
                continue
            if ch == "\\" and in_string:
                escape = True
                continue
            if ch == '"':
                in_string = not in_string
                if not in_string:
                    safe_positions.append(i + 1)
                continue
            if in_string:
                continue
            if ch in ("}", "]"):
                safe_positions.append(i + 1)
            elif ch == ",":
                safe_positions.append(i)

        for pos in reversed(safe_positions):
            candidate = s[:pos].rstrip()
            if candidate and candidate[-1] == ",":
                candidate = candidate[:-1]
            closed = LLMService._close_json(candidate)
            try:
                result = json.loads(closed)
                if isinstance(result, dict) and (
                    "question_text" in result or "options" in result
                ):
                    logger.info(
                        "Repaired truncated JSON at position %d/%d",
                        pos, len(s),
                    )
                    return result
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
            if ch == "\\" and in_string:
                escape = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch in ("{", "["):
                stack.append(ch)
            elif ch == "}" and stack and stack[-1] == "{":
                stack.pop()
            elif ch == "]" and stack and stack[-1] == "[":
                stack.pop()

        result = s
        if in_string:
            result += '"'
        for opener in reversed(stack):
            result += "]" if opener == "[" else "}"
        return result

    # ── Question building helpers (shared) ────────────────────────

    @staticmethod
    def _get_field(data: dict, *keys: str, default: str = "") -> str:
        """Try multiple possible field names, return the first non-empty."""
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

        raw_text = cls._get_field(
            data,
            "question_text", "question", "text", "stem",
            "question_stem", "questionText", "content",
        )
        q.text = re.sub(r"^\d+[\.\)\:]\s*", "", raw_text).strip()

        options_raw = cls._get_list_field(
            data,
            "options", "choices", "answers", "answer_options",
            "answerOptions", "mcq_options",
        )

        LABEL_LETTERS = ["A", "B", "C", "D", "E", "F", "G", "H"]
        NUMERIC_TO_LETTER = {
            str(i + 1): LABEL_LETTERS[i] for i in range(len(LABEL_LETTERS))
        }

        has_image_options = False

        for idx, opt_data in enumerate(options_raw):
            if isinstance(opt_data, str):
                label = (
                    LABEL_LETTERS[idx]
                    if idx < len(LABEL_LETTERS)
                    else str(idx + 1)
                )
                q.options.append(
                    OptionItem(
                        label=label,
                        option_type=OptionType.TEXT,
                        text=opt_data.strip(),
                    )
                )
                continue

            if not isinstance(opt_data, dict):
                continue

            raw_label = (
                str(
                    opt_data.get("label", opt_data.get("letter", chr(65 + idx)))
                )
                .strip()
                .upper()
            )
            label = NUMERIC_TO_LETTER.get(raw_label, raw_label)
            if label not in LABEL_LETTERS:
                label = (
                    LABEL_LETTERS[idx]
                    if idx < len(LABEL_LETTERS)
                    else raw_label
                )

            opt_type_str = (
                str(opt_data.get("type", "text")).strip().lower()
            )
            opt_text = str(
                opt_data.get(
                    "text",
                    opt_data.get("content", opt_data.get("value", "")),
                )
            ).strip()
            bbox_raw = opt_data.get(
                "bbox",
                opt_data.get("bounding_box", opt_data.get("boundingBox")),
            )

            opt_type = (
                OptionType.IMAGE if opt_type_str == "image" else OptionType.TEXT
            )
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
        if (
            options_section
            and isinstance(options_section, dict)
            and has_image_options
        ):
            section_bbox_raw = options_section.get("bbox")
            grid_raw = options_section.get(
                "grid", options_section.get("layout")
            )

            if (
                section_bbox_raw
                and isinstance(section_bbox_raw, list)
                and len(section_bbox_raw) == 4
            ):
                section_bbox = BoundingBox.from_list(section_bbox_raw)
                grid = grid_raw if isinstance(grid_raw, list) else None

                logger.info(
                    "Options section bbox: [%.0f,%.0f,%.0f,%.0f], grid: %s",
                    section_bbox.ymin,
                    section_bbox.xmin,
                    section_bbox.ymax,
                    section_bbox.xmax,
                    grid,
                )

                q.raw_json["_options_section_bbox"] = section_bbox
                q.raw_json["_options_grid"] = grid
            else:
                logger.warning(
                    "options_section missing valid bbox: %s", options_section
                )

        # Figures
        figures_raw = cls._get_list_field(
            data, "figures", "diagrams", "images", "embedded_figures"
        )
        for fig_data in figures_raw:
            if not isinstance(fig_data, dict):
                continue
            bbox_raw = fig_data.get(
                "bbox",
                fig_data.get("bounding_box", fig_data.get("boundingBox")),
            )
            if bbox_raw:
                bbox = BoundingBox.from_list(bbox_raw)
                caption = fig_data.get(
                    "caption", fig_data.get("description", "")
                )
                q.figures.append(Figure(bbox=bbox, caption=caption))
                logger.info(
                    "Figure bbox: [%.0f,%.0f,%.0f,%.0f] caption=%s",
                    bbox.ymin, bbox.xmin, bbox.ymax, bbox.xmax, caption,
                )

        # Validation
        if not q.text and not q.options:
            logger.warning(
                "Extraction produced empty question! Raw JSON:\n%s",
                json.dumps(data, indent=2, ensure_ascii=False)[:2000],
            )
            raise ValueError(
                "LLM returned JSON but the question text and options "
                "are empty.\n\n"
                "This usually means the model returned an unexpected "
                "format.\n\n"
                f"Raw response keys: {list(data.keys())}\n\n"
                f"Raw JSON (first 800 chars):\n"
                f"{json.dumps(data, indent=2, ensure_ascii=False)[:800]}"
            )

        return q
