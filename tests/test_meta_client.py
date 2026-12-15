"""meta_client.chat_json wire compatibility — offline via mock transport.

Covers the muse-ember-1.1 probe findings defensively: strict json_schema
round-trips values containing ``<``/``>`` untruncated, and an HTTP 400 caused
by unsupported optional fields (reasoning_effort / prompt_cache_key) retries
once with those fields stripped instead of failing the call.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import meta_client
import pytest
from config import Settings


def _settings() -> Settings:
    return Settings(
        use_mock_muse=False,
        meta_model_api_key="test-key",
        meta_model_api_base_url="https://api.meta.ai/v1",
        muse_model_id="muse-ember-1.1",
    )


def _install_transport(monkeypatch, handler):
    real_client = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(meta_client.httpx, "AsyncClient", factory)


_SCHEMA = {
    "type": "object",
    "properties": {"name": {"type": "string"}},
    "required": ["name"],
    "additionalProperties": False,
}


def _completion(content: dict) -> dict:
    return {
        "id": "chatcmpl-test",
        "choices": [{"message": {"content": json.dumps(content)}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def test_chat_json_angle_bracket_roundtrip(monkeypatch):
    seen_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_payloads.append(json.loads(request.content))
        return httpx.Response(200, json=_completion({"name": "Acme <Holdings> Corp"}))

    _install_transport(monkeypatch, handler)
    parsed, usage = asyncio.run(
        meta_client.chat_json(
            _settings(),
            model="muse-ember-1.1",
            system="Return the company name verbatim.",
            user='Company: "Acme <Holdings> Corp"',
            schema_name="company_name",
            schema=_SCHEMA,
        )
    )
    assert parsed == {"name": "Acme <Holdings> Corp"}
    assert usage["total_tokens"] == 15
    # Strict schema contract is preserved on the wire.
    assert seen_payloads[0]["response_format"]["json_schema"]["strict"] is True
    assert seen_payloads[0]["model"] == "muse-ember-1.1"


def test_chat_json_optional_param_fallback(monkeypatch):
    seen_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        seen_payloads.append(payload)
        if "reasoning_effort" in payload or "prompt_cache_key" in payload:
            return httpx.Response(400, json={"error": "unsupported parameter"})
        return httpx.Response(200, json=_completion({"name": "Acme Corp"}))

    _install_transport(monkeypatch, handler)
    parsed, _usage = asyncio.run(
        meta_client.chat_json(
            _settings(),
            model="muse-ember-1.1",
            system="Return the company name.",
            user="Company: Acme Corp",
            schema_name="company_name",
            schema=_SCHEMA,
            reasoning_effort="low",
            prompt_cache_key="test-key-1",
        )
    )
    assert parsed == {"name": "Acme Corp"}
    assert len(seen_payloads) == 2
    assert seen_payloads[0].get("reasoning_effort") == "low"
    assert "reasoning_effort" not in seen_payloads[1]
    assert "prompt_cache_key" not in seen_payloads[1]
    # The strict schema itself is never relaxed by the fallback.
    assert seen_payloads[1]["response_format"]["json_schema"]["strict"] is True


def test_chat_json_400_without_optional_params_still_refuses(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "bad request body"})

    _install_transport(monkeypatch, handler)
    with pytest.raises(meta_client.MetaCallError):
        asyncio.run(
            meta_client.chat_json(
                _settings(),
                model="muse-ember-1.1",
                system="Return the company name.",
                user="Company: Acme",
                schema_name="company_name",
                schema=_SCHEMA,
            )
        )
