"""The AI client speaks OpenQCore's protocol (session + X-API-Key + content) and plain OpenAI's."""

import asyncio

import httpx

from tests.harness import pgsession

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.modules.ai import llm  # noqa: E402


def settings(base: str, model: str = "") -> Settings:
    return Settings.model_construct(env="dev", ai_base_url=base, ai_model=model, ai_timeout_s=5.0,
                                    ai_api_key=__import__("pydantic").SecretStr("oqc_live_test"))


def test_json_is_found_inside_fences_and_sentences():
    assert llm._json_from('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm._json_from('Here you go: {"a": 2} hope it helps') == {"a": 2}
    assert llm._json_from("no json") is None


def test_openqcore_protocol(monkeypatch):
    calls: list[tuple[str, dict, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = __import__("json").loads(request.content or b"{}")
        calls.append((request.url.path, body, dict(request.headers)))
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.url.path.endswith("/sessions"):
            return httpx.Response(201, json={"id": f"s-{len(calls)}"})
        return httpx.Response(200, json={"content": '{"ok": true}', "session_id": body["session_id"]})

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    s = settings("https://api.openqcore.com/api/v1")
    assert llm.enabled(s)  # model defaults to "pulse" on OpenQCore
    assert asyncio.run(llm.chat_json(s, "sys", [{"role": "user", "content": "hi"}])) == {"ok": True}
    assert asyncio.run(llm.chat_json(s, "sys", [{"role": "user", "content": "again"}])) == {"ok": True}
    paths = [c[0] for c in calls]
    # a fresh session per request (no history shared between people), deleted afterwards
    assert paths == ["/api/v1/sessions", "/api/v1/chat/completions", "/api/v1/sessions/s-1",
                     "/api/v1/sessions", "/api/v1/chat/completions", "/api/v1/sessions/s-4"]
    chat = calls[1]
    assert chat[1]["session_id"] == "s-1" and chat[1]["model"] == "pulse" and "response_format" not in chat[1]
    assert chat[1]["messages"][0]["role"] == "system" and chat[1]["raw"] is True
    assert chat[2]["x-api-key"] == "oqc_live_test"


def test_openai_protocol(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer oqc_live_test"
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"x": 1}'}}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    s = settings("https://api.example.com/v1", model="small")
    assert asyncio.run(llm.chat_json(s, "sys", [{"role": "user", "content": "hi"}])) == {"x": 1}
    assert not llm.enabled(settings("https://api.example.com/v1"))  # other providers need a model name


def test_openqcore_platform_api_is_standard_and_stateless(monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers.get("authorization"), __import__("json").loads(request.content)))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": 1}'}}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    s = settings("https://api.openqcore.com/v1")
    assert asyncio.run(llm.chat_json(s, "sys", [{"role": "user", "content": "hi"}])) == {"ok": 1}
    path, auth, body = seen[0]
    assert path == "/v1/chat/completions" and auth == "Bearer oqc_live_test" and len(seen) == 1  # no session call
    assert body["model"] == "pulse" and body["response_format"] == {"type": "json_object"}
