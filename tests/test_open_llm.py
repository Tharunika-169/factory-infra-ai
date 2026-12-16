import io
import json

from agents.open_llm import OpenLLM


class Reply(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


def fake_opener(text, seen):
    def opener(request, timeout):
        seen.append((request, timeout))
        return Reply(json.dumps({"choices": [{"message": {"content": text}}]}).encode())
    return opener


def test_sends_a_chat_request_and_returns_the_text():
    seen = []
    llm = OpenLLM(model="m", base_url="http://x/v1/", api_key="", opener=fake_opener("hello", seen))
    assert llm.complete("hi") == "hello"
    req = seen[0][0]
    assert req.full_url == "http://x/v1/chat/completions"
    body = json.loads(req.data)
    assert body["model"] == "m" and body["messages"] == [{"role": "user", "content": "hi"}]
    assert not req.has_header("Authorization")          # local Ollama needs no key


def test_key_is_sent_only_when_given_and_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("FACTORY_LLM_API_KEY", "secret")
    monkeypatch.setenv("FACTORY_LLM_MODEL", "free-model")
    seen = []
    llm = OpenLLM(opener=fake_opener("ok", seen))
    llm.complete("x")
    assert seen[0][0].get_header("Authorization") == "Bearer secret" and llm.model == "free-model"


def test_empty_content_becomes_empty_string():
    llm = OpenLLM(opener=fake_opener(None, []))
    assert llm.complete("x") == ""


def test_grok_preset_uses_xai_endpoint_and_key_from_environment(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "k")
    monkeypatch.delenv("FACTORY_LLM_MODEL", raising=False)
    seen = []
    from agents.open_llm import OpenLLM as L
    llm = L.grok(opener=fake_opener("ok", seen))
    llm.complete("x")
    req = seen[0][0]
    assert req.full_url == "https://api.x.ai/v1/chat/completions"
    assert req.get_header("Authorization") == "Bearer k"


def test_groq_preset_uses_groq_endpoint_and_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "g")
    monkeypatch.delenv("FACTORY_LLM_MODEL", raising=False)
    seen = []
    from agents.open_llm import OpenLLM as L
    L.groq(opener=fake_opener("ok", seen)).complete("x")
    assert seen[0][0].full_url == "https://api.groq.com/openai/v1/chat/completions"
    assert seen[0][0].get_header("Authorization") == "Bearer g"


def test_a_busy_server_is_retried_and_a_real_error_is_explained():
    import urllib.error
    calls = []

    def opener(request, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError("u", 429, "busy", {"retry-after": "1"}, io.BytesIO(b"slow down"))
        return Reply(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode())

    naps = []
    llm = OpenLLM(model="m", base_url="http://x", api_key="", opener=opener, sleep=naps.append)
    assert llm.complete("hi") == "ok" and len(calls) == 3 and naps == [1.0, 1.0]

    def broken(request, timeout):
        raise urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b'{"error":"bad model"}'))

    import pytest
    with pytest.raises(RuntimeError, match="bad model"):
        OpenLLM(model="m", base_url="http://x", api_key="", opener=broken, sleep=lambda s: None).complete("hi")


def test_other_presets_use_their_own_endpoint_and_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g"); monkeypatch.setenv("OPENROUTER_API_KEY", "o")
    monkeypatch.delenv("FACTORY_LLM_MODEL", raising=False)
    for make, host, key in ((OpenLLM.gemini, "generativelanguage.googleapis.com", "Bearer g"),
                            (OpenLLM.openrouter, "openrouter.ai", "Bearer o"), (OpenLLM.ollama, "localhost:11434", None)):
        seen = []
        make(opener=fake_opener("ok", seen)).complete("x")
        assert host in seen[0][0].full_url and seen[0][0].get_header("Authorization") == key
