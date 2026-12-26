"""
Async client for the Google Gemini REST API.

Provides the same interface as GroqService so that the AIProvider
can swap between them transparently.
"""

import asyncio
import logging
from typing import Any, Dict, Optional

import httpx

from config import get_settings

logger = logging.getLogger(__name__)


class GeminiService:
    """Thin async wrapper around the Gemini HTTP API."""

    MAX_RETRIES = 3
    BACKOFF_BASE = 1.5  # seconds
    GENERATE_TIMEOUT = 25.0  # Leave room for retries within the 90s analysis deadline.

    def __init__(self) -> None:
        settings = get_settings()
        self.api_key: str = settings.GEMINI_API_KEY
        self.default_model: str = settings.GEMINI_DEFAULT_MODEL

    # ── Internal helpers ──────────────────────────────────────────────────

    async def _request(
        self,
        model: str,
        json_body: Dict[str, Any],
        timeout: float = GENERATE_TIMEOUT,
    ) -> Dict[str, Any]:
        """
        Send an HTTP request to Gemini with retries and exponential backoff.
        """
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is not set in the environment.")

        headers = {"Content-Type": "application/json", "x-goog-api-key": self.api_key}
        last_exc: Optional[Exception] = None

        for attempt in range(1, self.MAX_RETRIES + 1):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await client.post(
                        url, headers=headers, json=json_body
                    )
                    response.raise_for_status()
                    result = response.json()
                    result.setdefault("modelVersion", model)
                    return result
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if 400 <= status < 500 and status not in (408, 429):
                    raise RuntimeError(f"Gemini request failed (HTTP {status})") from None
                last_exc = RuntimeError(f"HTTP {status}")
                if status == 503 and model in ("gemini-helium", "gemini-3.8-flash"):
                    model = "gemini-3.5-flash-lite"
            except httpx.RequestError as exc:
                last_exc = exc
                if isinstance(exc, httpx.TimeoutException) and model == "gemini-helium":
                    model = "gemini-3.5-flash-lite"

            if attempt < self.MAX_RETRIES:
                logger.warning("Gemini attempt %d failed: %s. Retrying with %s", attempt, last_exc, model)
                await asyncio.sleep(self.BACKOFF_BASE ** attempt)

        raise RuntimeError(f"Gemini request failed after {self.MAX_RETRIES} attempts: {last_exc}")

    # ── Public API ────────────────────────────────────────────────────────

    async def analyze_image(
        self,
        image_base64: str,
        prompt: str,
        *,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send an image (base64-encoded) to Gemini for analysis.

        Returns a dict matching the GroqService interface:
            {"response": "<text>", "model": "<model>"}
        """
        model_to_use = model or self.default_model

        body = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": "image/jpeg",
                                "data": image_base64,
                            }
                        },
                    ]
                }
            ],
            "generationConfig": {
                "maxOutputTokens": 2048,
                "responseMimeType": "application/json",
            },
        }

        if model_to_use in ("gemini-helium", "gemini-3.5-flash-lite"):
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "minimal"}

        raw_response = await self._request(model_to_use, body)

        try:
            text_content = raw_response["candidates"][0]["content"]["parts"][0]["text"]
            actual_model = raw_response["modelVersion"]
        except (KeyError, IndexError) as e:
            logger.error("Unexpected Gemini API response structure: %s", raw_response)
            raise ValueError(f"Failed to parse Gemini response: {e}")

        return {
            "response": text_content,
            "model": actual_model,
        }
