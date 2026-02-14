"""
Groq API wrapper service.

Sends an exam question image to Groq's vision-capable models and receives
structured JSON with question text, options, figures, and bounding boxes.

Uses the official Groq Python SDK (groq).
"""

from __future__ import annotations

import base64
import io
import logging
from typing import Optional

from PIL import Image

from services.llm_service import LLMService, EXTRACTION_PROMPT, CONCISE_SUFFIX

logger = logging.getLogger(__name__)

# Maximum base64-encoded payload Groq accepts (4 MB).
_MAX_BASE64_BYTES = 4 * 1024 * 1024


class GroqService(LLMService):
    """Handles communication with the Groq API for vision-based extraction."""

    def __init__(
        self,
        api_key: str,
        model_name: str = "meta-llama/llama-4-scout-17b-16e-instruct",
    ):
        super().__init__(api_key, model_name)
        self._client = None  # groq.Groq instance
        self._configure()

    # ── LLMService interface ──────────────────────────────────────

    @property
    def provider_name(self) -> str:
        return "Groq"

    def _ensure_configured(self) -> None:
        if self._client is None:
            raise RuntimeError(
                "Groq is not configured.\n\n"
                "Please set your Groq API key in\n"
                "  ~/.easy_paper/settings.json\n"
                "or set the GROQ_API_KEY environment variable."
            )

    def _call_llm(
        self, img: Image.Image, concise: bool = False,
    ) -> tuple[str, int, int]:
        """Encode the image as base64 and call Groq chat completions."""
        prompt = EXTRACTION_PROMPT
        if concise:
            prompt += CONCISE_SUFFIX

        b64_data = self._encode_image(img)

        try:
            response = self._client.chat.completions.create(
                model=self._model_name,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{b64_data}",
                                },
                            },
                        ],
                    }
                ],
                temperature=0.1,
                max_tokens=25000,
            )
        except Exception as exc:
            self._handle_api_error(exc)

        # Extract response text and token counts
        raw_text = ""
        input_tokens = 0
        output_tokens = 0

        try:
            choice = response.choices[0]
            raw_text = (choice.message.content or "").strip()
        except (IndexError, AttributeError):
            pass

        try:
            usage = getattr(response, "usage", None)
            if usage:
                input_tokens = getattr(usage, "prompt_tokens", 0) or 0
                output_tokens = getattr(usage, "completion_tokens", 0) or 0
        except Exception:
            pass

        return raw_text, input_tokens, output_tokens

    # ── Configuration ─────────────────────────────────────────────

    def _configure(self) -> None:
        """Create a fresh Groq client."""
        if not self._api_key:
            logger.warning("Groq API key is empty — calls will fail.")
            self._client = None
            return

        try:
            from groq import Groq
        except ImportError:
            logger.error(
                "groq package is not installed. "
                "Run: pip install groq"
            )
            self._client = None
            return

        self._client = None
        self._client = Groq(api_key=self._api_key)
        masked = (
            self._api_key[:4] + "****" + self._api_key[-4:]
            if len(self._api_key) > 8
            else "****"
        )
        logger.info("Groq client configured with key %s", masked)

    # ── Image encoding ────────────────────────────────────────────

    @staticmethod
    def _encode_image(img: Image.Image) -> str:
        """Encode a PIL Image to a base64 JPEG string.

        If the resulting payload exceeds Groq's 4 MB limit the image is
        progressively down-scaled until it fits.
        """
        quality = 90
        for attempt in range(5):
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            if len(b64) <= _MAX_BASE64_BYTES:
                return b64
            # Shrink the image by 25 % and lower quality
            w, h = img.size
            img = img.resize((int(w * 0.75), int(h * 0.75)), Image.LANCZOS)
            quality = max(50, quality - 10)
            logger.info(
                "Image too large for Groq (attempt %d), "
                "resized to %dx%d quality=%d",
                attempt + 1, img.size[0], img.size[1], quality,
            )

        # Final fallback — return whatever we have
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=50)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    # ── Error handling ────────────────────────────────────────────

    def _handle_api_error(self, exc: Exception) -> None:
        """Translate Groq SDK exceptions into user-friendly RuntimeErrors."""
        error_str = str(exc)
        exc_type = type(exc).__name__

        # Network / DNS errors
        if (
            "getaddrinfo" in error_str
            or "Name or service not known" in error_str
        ):
            raise RuntimeError(
                "No internet connection.\n\n"
                "Could not reach the Groq API server.\n"
                "Please check your network connection and try again."
            ) from exc
        if (
            "ConnectionError" in exc_type
            or "TimeoutError" in exc_type
            or "ConnectTimeout" in error_str
            or "ConnectionRefused" in error_str
            or "Timeout" in exc_type
        ):
            raise RuntimeError(
                "Network connection failed.\n\n"
                "Could not connect to the Groq API.\n"
                "Please check your internet connection or firewall settings."
            ) from exc

        # Rate limit / quota
        if (
            "429" in error_str
            or "rate_limit" in error_str.lower()
            or "RateLimitError" in exc_type
        ):
            masked = (
                self._api_key[:8] + "****" + self._api_key[-4:]
                if len(self._api_key) > 12
                else "****"
            )
            raise RuntimeError(
                "Groq API rate limit reached.\n\n"
                f"Key used: {masked}\n"
                f"Model: {self._model_name}\n\n"
                "Please wait a moment and try again, or switch to a\n"
                "different provider in Settings."
            ) from exc

        # Model not found
        if "404" in error_str or "not_found" in error_str.lower():
            raise RuntimeError(
                f"Model '{self._model_name}' was not found on Groq.\n\n"
                "Go to Settings and pick a valid model, e.g.:\n"
                "  • meta-llama/llama-4-scout-17b-16e-instruct\n"
                "  • meta-llama/llama-4-maverick-17b-128e-instruct"
            ) from exc

        # Authentication
        if (
            "401" in error_str
            or "403" in error_str
            or "AuthenticationError" in exc_type
            or "invalid_api_key" in error_str.lower()
        ):
            raise RuntimeError(
                "Invalid Groq API key.\n\n"
                "Your Groq API key was rejected.\n"
                "Please check your key in ~/.easy_paper/settings.json"
            ) from exc

        raise
