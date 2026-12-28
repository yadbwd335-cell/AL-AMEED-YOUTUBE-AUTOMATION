"""Schema-validated text fallback using Cloudflare Workers AI and the shared daily neuron budget."""

from __future__ import annotations

import logging
import math
import time
from typing import TypeVar

import requests
from pydantic import BaseModel, ValidationError

from yt_automator.database import Database
from yt_automator.errors import AIError
from yt_automator.images import DAILY_NEURONS

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
MODEL = "@cf/meta/llama-3.2-1b-instruct"
_INPUT_NEURONS_PER_TOKEN = 0.002457
_OUTPUT_NEURONS_PER_TOKEN = 0.018252
_MAX_OUTPUT_TOKENS = 2048


class CloudflareTextClient:
    def __init__(self, account_id: str, api_token: str, db: Database,
                 session: requests.Session | None = None):
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{MODEL}"
        self.headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        self.db = db
        self.session = session or requests.Session()

    def generate(self, prompt: str, schema: type[T], *, temperature: float = 1.0) -> T:
        schema_text = schema.model_json_schema()
        instruction = (
            "Return only one valid JSON object. It must match this JSON Schema exactly. "
            "Do not include markdown fences or commentary.\n"
            f"JSON SCHEMA:\n{schema_text}\n\nTASK:\n{prompt}"
        )
        input_tokens = max(1, math.ceil(len(instruction) / 4))
        reserve = math.ceil(input_tokens * _INPUT_NEURONS_PER_TOKEN
                            + _MAX_OUTPUT_TOKENS * _OUTPUT_NEURONS_PER_TOKEN)
        if not self.db.reserve_neurons(reserve, DAILY_NEURONS):
            raise AIError("Cloudflare shared daily neuron budget is exhausted")
        payload = {"prompt": instruction, "max_tokens": _MAX_OUTPUT_TOKENS,
                   "temperature": max(0.0, min(1.0, temperature))}
        last_reason = "unknown error"
        for attempt in range(3):
            try:
                response = self.session.post(self.url, headers=self.headers, json=payload, timeout=90)
                if response.status_code in (408, 429, 500, 502, 503, 504):
                    last_reason = f"HTTP {response.status_code}"
                    if attempt < 2:
                        time.sleep(2 * (attempt + 1))
                        continue
                response.raise_for_status()
                content = response.json().get("result", {}).get("response", "")
                if not isinstance(content, str) or not content.strip():
                    raise AIError("Cloudflare returned an empty text response")
                return schema.model_validate_json(content)
            except (requests.RequestException, ValueError, ValidationError, KeyError, TypeError) as exc:
                last_reason = f"{type(exc).__name__}: {exc}"
                if isinstance(exc, requests.HTTPError) and exc.response is not None:
                    if exc.response.status_code in (401, 403):
                        break
                if attempt < 2:
                    time.sleep(2 * (attempt + 1))
        raise AIError(f"Cloudflare text generation failed: {last_reason}")
