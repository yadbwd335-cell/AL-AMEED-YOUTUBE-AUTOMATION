from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from yt_automator.cloudflare_text import CloudflareTextClient
from yt_automator.errors import AIError


class Answer(BaseModel):
    value: int


class Session:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def post(self, url, headers, json, timeout):
        self.calls.append((url, headers, json, timeout))
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"result": {"response": '{"value": 7}'}},
            raise_for_status=lambda: None,
        )


def test_cloudflare_text_returns_schema_validated_json(settings, db):
    session = Session({})
    client = CloudflareTextClient("a" * 32, "token", db, session)
    result = client.generate("Say value seven", Answer)
    assert result.value == 7
    assert len(session.calls) == 1
    assert session.calls[0][2]["max_tokens"] == 2048
    assert "JSON SCHEMA" in session.calls[0][2]["prompt"]


def test_cloudflare_text_reserves_shared_neuron_budget(settings, db):
    session = Session({})
    client = CloudflareTextClient("a" * 32, "token", db, session)
    assert db.reserve_neurons(9_499, 9_500)
    with pytest.raises(AIError, match="shared daily neuron budget"):
        client.generate("small prompt", Answer)
    assert session.calls == []


def test_cloudflare_text_rejects_invalid_json(settings, db):
    session = Session({})
    session.post = lambda *args, **kwargs: SimpleNamespace(
        status_code=200, json=lambda: {"result": {"response": "not json"}},
        raise_for_status=lambda: None,
    )
    client = CloudflareTextClient("a" * 32, "token", db, session)
    with pytest.raises(AIError, match="Cloudflare text generation failed"):
        client.generate("prompt", Answer)
