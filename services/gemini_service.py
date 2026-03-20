"""
Gemini API wrapper service.

Sends an exam question image to Google Gemini Pro Vision and receives
structured JSON with question text, options, figures, and bounding boxes.

Uses the new google-genai SDK (google.genai).
"""

from __future__ import annotations

import logging
from typing import Optional

from google import genai
from google.genai import types
from PIL import Image

from services.llm_service import LLMService, EXTRACTION_PROMPT, CONCISE_SUFFIX

logger = logging.getLogger(__name__)


class GeminiService(LLMService):
    """Handles communication with the Google Gemini API via google-genai SDK."""

    def __init__(self, api_key: str, model_name: str = "gemini-2.5-flash"):
        super().__init__(api_key, model_name)
        self._client: Optional[genai.Client] = None
        self._configure()

    # Ã¢â€â‚¬Ã¢â€â‚¬ LLMService interface Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

    @property
    def provider_name(self) -> str:
        return "Gemini"

    def _ensure_configured(self) -> None:
        if self._client is None:
            raise RuntimeError(
                "Gemini is not configured.\n\n"
                "Please set your Gemini API key in\n"
                "  ~/.easy_paper/settings.json\n"
                "or set the GEMINI_API_KEY environment variable."
            )

    def _call_llm(
        self, img: Image.Image, concise: bool = False,
    ) -> tuple[str, int, int]:
        """Send image to Gemini and return (raw_text, input_tokens, output_tokens)."""
        prompt = EXTRACTION_PROMPT
        if concise:
            prompt += CONCISE_SUFFIX

        try:
            response = self._client.models.generate_content(
                model=self._model_name,
                contents=[prompt, img],
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    max_output_tokens=25000,
                    response_mime_type="application/json",
                ),
            )
        except Exception as exc:
            self._handle_api_error(exc)

        # Extract token counts from response metadata
        input_tokens = 0
        output_tokens = 0
        try:
            usage = getattr(response, "usage_metadata", None)
            if usage:
                input_tokens = getattr(usage, "prompt_token_count", 0) or 0
                output_tokens = (
                    getattr(usage, "candidates_token_count", 0) or 0
                )
        except Exception:
            pass  # token counts are optional Ã¢â‚¬â€ never crash

        return response.text.strip(), input_tokens, output_tokens

    # Ã¢â€â‚¬Ã¢â€â‚¬ Configuration Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

    def _configure(self) -> None:
        """Configure the Gemini client with the API key."""
        if not self._api_key:
            self._client = None
            return
        self._client = None
        self._client = genai.Client(api_key=self._api_key)

    # Ã¢â€â‚¬Ã¢â€â‚¬ Error handling Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬

    def _handle_api_error(self, exc: Exception) -> None:
        """Translate Gemini SDK exceptions into user-friendly RuntimeErrors."""
        error_str = str(exc)
        error_l = error_str.lower()

        # Network / DNS errors
        if (
            "getaddrinfo" in error_str
            or "Name or service not known" in error_str
        ):
            raise RuntimeError(
                "No internet connection.\n\n"
                "Could not reach the Gemini API server.\n"
                "Please check your network connection and try again."
            ) from exc
        if (
            "ConnectionError" in type(exc).__name__
            or "TimeoutError" in type(exc).__name__
            or "ConnectTimeout" in error_str
            or "ConnectionRefused" in error_str
            or "NewConnectionError" in error_str
            or "winerror 10060" in error_l
            or "failed to respond" in error_l
            or "connectex" in error_l
        ):
            raise RuntimeError(
                "Network connection failed.\n\n"
                "Could not connect to the Gemini API.\n"
                "Please check your internet connection or firewall settings."
            ) from exc

        # API quota exhausted
        if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str:
            masked = (
                self._api_key[:8] + "****" + self._api_key[-4:]
                if len(self._api_key) > 12
                else "****"
            )
            raise RuntimeError(
                "API quota exhausted.\n\n"
                f"Key used: {masked}\n"
                f"Model: {self._model_name}\n\n"
                "This key's free-tier daily limit has been reached.\n\n"
                "IMPORTANT: If you changed to a new key and still see\n"
                "this error, both keys may belong to the SAME Google\n"
                "Cloud project (they share one quota).\n\n"
                "To get a separate quota, create a NEW project at:\n"
                "  https://aistudio.google.com/\n"
                "  Ã¢â€ â€™ Get API key Ã¢â€ â€™ Create in NEW project\n\n"
                "Or wait until tomorrow (quota resets daily)."
            ) from exc

        # Model not found
        if "404" in error_str or "NOT_FOUND" in error_str:
            raise RuntimeError(
                f"Model '{self._model_name}' was not found.\n\n"
                "Go to Settings and pick a valid model, e.g.:\n"
                "  - gemini-3-flash-preview\n"
                "  - gemini-3.1-flash-lite-preview\n"
                "  - gemini-2.5-flash"
            ) from exc

        # API key invalid
        if (
            "401" in error_str
            or "403" in error_str
            or "API_KEY_INVALID" in error_str
        ):
            raise RuntimeError(
                "Invalid API key.\n\n"
                "Your Gemini API key was rejected.\n"
                "Please check your API key in ~/.easy_paper/settings.json"
            ) from exc

        raise


