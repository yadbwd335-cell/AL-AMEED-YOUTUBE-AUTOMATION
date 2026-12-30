"""Gemini client with schema-validated JSON, retries and a model cascade."""

from __future__ import annotations

import logging
import random
import time
from pathlib import Path
from typing import Literal, TypeVar

import httpx2
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from yt_automator.cloudflare_text import CloudflareTextClient
from yt_automator.database import Database
from yt_automator.errors import AIError

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

_TRANSIENT_CODES = {408, 429, 500, 502, 503, 504}
_AUTH_CODES = {401, 403}
_TIMEOUT_MS = 120_000
_COOLDOWN_SECONDS = 600


class VideoContentReview(BaseModel):
    """AI-assisted content review. A clear result still requires an adult's approval."""

    verdict: Literal["clear_for_adult_review", "needs_adult_review", "reject"]
    summary: str
    issues: list[str]
    confidence: float


class AIClient:
    def __init__(self, api_key: str, models: tuple[str, ...], writer_models: tuple[str, ...] = (), *,
                 attempts: int = 3, client: genai.Client | None = None, cloudflare_account_id: str = "",
                 cloudflare_api_token: str = "", db: Database | None = None):
        self.models = models
        self.writer_models = writer_models
        self.attempts = attempts
        self.unavailable: dict[str, str] = {}  # model -> reason, reported in the run summary
        self._busy_until: dict[str, float] = {}  # overloaded models are asked last until then
        self._client = client or (genai.Client(
            api_key=api_key, http_options=types.HttpOptions(timeout=_TIMEOUT_MS)) if api_key else None)
        self._cloudflare = (CloudflareTextClient(cloudflare_account_id, cloudflare_api_token, db)
                            if cloudflare_account_id and cloudflare_api_token and db else None)

    def generate(self, prompt: str, schema: type[T], *, temperature: float = 1.0, writer: bool = False) -> T:
        """Returns a validated ``schema`` instance from the first model that produces one.

        ``writer`` asks the stronger models first.
        """
        config = types.GenerateContentConfig(
            response_mime_type="application/json", response_schema=schema, temperature=temperature,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        last_error: Exception | None = None

        wanted = dict.fromkeys((self.writer_models if writer else ()) + self.models) if self._client else {}
        now = time.monotonic()
        for model in sorted(wanted, key=lambda m: self._busy_until.get(m, 0) > now):  # keeps the order otherwise
            if model in self.unavailable:
                continue
            for attempt in range(1, self.attempts + 1):
                try:
                    response = self._client.models.generate_content(model=model, contents=prompt, config=config)
                    return schema.model_validate_json(response.text or "")
                except errors.APIError as exc:
                    last_error = exc
                    if exc.code in _AUTH_CODES or "API key not valid" in str(exc):
                        if self._cloudflare is None:
                            raise AIError(f"Gemini rejected the API key or project: {exc}") from exc
                        self.unavailable[model] = "Gemini credentials rejected; using Cloudflare fallback"
                        break
                    if exc.code == 404:
                        # A retired model stays retired: do not ask it again in this run.
                        self.unavailable[model] = "model not found or retired; update the model list"
                    if exc.code == 429 and "PerDay" in str(exc):
                        self.unavailable[model] = "the free daily limit is used up"
                        logger.warning("Model %s: free daily limit reached", model)
                        break
                    if exc.code not in _TRANSIENT_CODES:
                        logger.warning("Model %s failed (%s); trying the next model", model, exc.code)
                        break
                    reason = f"HTTP {exc.code}"
                except (httpx2.HTTPError, ValidationError) as exc:
                    # A malformed answer is random, so the same model is worth asking again.
                    last_error = exc
                    reason = type(exc).__name__
                logger.warning("Model %s attempt %d/%d failed: %s", model, attempt, self.attempts, reason)
                hung = isinstance(last_error, httpx2.TimeoutException)
                if attempt == self.attempts or hung:
                    self._busy_until[model] = time.monotonic() + _COOLDOWN_SECONDS
                    break  # a model that hangs once usually hangs again
                # Free limits are counted per minute, so a 429 needs a longer pause.
                pause = 20 * attempt if reason == "HTTP 429" else min(30, 5 * 2 ** (attempt - 1))
                time.sleep(pause + random.uniform(0, 2))  # noqa: S311
        if self._cloudflare is not None:
            try:
                return self._cloudflare.generate(prompt, schema, temperature=temperature)
            except AIError as exc:
                logger.warning("Cloudflare text fallback failed: %s", exc)
                raise AIError(f"Gemini and Cloudflare failed. Gemini: {last_error}; Cloudflare: {exc}") from exc
        raise AIError(f"All Gemini models failed. Last error: {last_error}") from last_error

    def missing_models(self) -> list[str]:
        """Configured models that the API key cannot use."""
        if self._client is None:
            return list(dict.fromkeys(self.models + self.writer_models))
        available = {(m.name or "").removeprefix("models/") for m in self._client.models.list()}
        return [m for m in dict.fromkeys(self.models + self.writer_models) if m not in available]

    def review_video(self, video_path: Path) -> VideoContentReview:
        """Inspect the rendered video with Gemini. This is advisory and never authorizes publishing."""
        if self._client is None:
            raise AIError("Video content review requires a configured Gemini API key")
        if not video_path.is_file():
            raise AIError(f"Video file not found: {video_path}")

        uploaded = None
        try:
            uploaded = self._client.files.upload(file=video_path)
            deadline = time.monotonic() + 300
            while getattr(uploaded.state, "name", str(uploaded.state)) == "PROCESSING":
                if time.monotonic() >= deadline:
                    raise AIError("Gemini video processing timed out")
                time.sleep(5)
                uploaded = self._client.files.get(name=uploaded.name)

            state = getattr(uploaded.state, "name", str(uploaded.state))
            if state != "ACTIVE":
                raise AIError(f"Gemini could not process the video (state: {state})")

            prompt = (
                "Review this complete video as an advisory quality and child-audience safety check. "
                "Assess whether the story, visuals, spoken words, music and sound effects are suitable "
                "for young children; flag frightening, dangerous imitation, bullying, hateful or sexual "
                "content, misleading educational claims, disturbing or medical-looking imagery, broken "
                "character continuity, unreadable captions, and obvious technical/content defects. "
                "Do not infer that copyright is cleared; note any recognizable third-party characters, "
                "music or footage as a concern. Be conservative: uncertainty means needs_adult_review. "
                "Return verdict clear_for_adult_review only when no material concern is detected. "
                "This verdict is NOT permission to publish. An adult must still inspect the video and "
                "confirm its Made for Kids audience setting. Confidence must be between 0 and 1."
            )
            config = types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=VideoContentReview,
                temperature=0.1,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            )
            last_error = None
            for model in self.models:
                try:
                    response = self._client.models.generate_content(
                        model=model, contents=[uploaded, prompt], config=config
                    )
                    return VideoContentReview.model_validate_json(response.text or "")
                except (errors.APIError, ValidationError, httpx2.HTTPError) as exc:
                    last_error = exc
                    logger.warning("Video review model %s failed: %s", model, exc)
            raise AIError(f"All configured Gemini models failed video review: {last_error}") from last_error
        finally:
            if uploaded is not None:
                try:
                    self._client.files.delete(name=uploaded.name)
                except Exception as exc:
                    logger.warning("Could not delete temporary Gemini video upload: %s", exc)
