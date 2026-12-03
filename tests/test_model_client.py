from types import SimpleNamespace

import ollama
import pytest

from solo_dm.model_client import ModelUnavailable, OllamaClient, ScriptedClient


def test_scripted_client_returns_in_order_and_records() -> None:
    c = ScriptedClient(["one", "two"])
    assert c.generate([{"role": "user", "content": "a"}], {"type": "object"}) == "one"
    assert c.generate([{"role": "user", "content": "b"}]) == "two"
    assert c.calls[0] == ([{"role": "user", "content": "a"}], {"type": "object"})
    assert c.calls[1][1] is None


def test_scripted_client_exhausted() -> None:
    c = ScriptedClient([])
    with pytest.raises(AssertionError, match="exhausted"):
        c.generate([])


def _client() -> OllamaClient:
    return OllamaClient("http://localhost:9", "mymodel:7b", 0.8, 4096)


def test_preflight_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(self):  # noqa: ANN001
        raise ConnectionError("refused")

    monkeypatch.setattr(ollama.Client, "list", boom)
    with pytest.raises(ModelUnavailable, match="ollama serve"):
        _client().preflight()


def test_preflight_missing_model(monkeypatch: pytest.MonkeyPatch) -> None:
    listing = SimpleNamespace(models=[SimpleNamespace(model="other:1b")])
    monkeypatch.setattr(ollama.Client, "list", lambda self: listing)
    with pytest.raises(ModelUnavailable, match="ollama pull mymodel:7b"):
        _client().preflight()


def test_preflight_ok_with_latest_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    listing = SimpleNamespace(models=[SimpleNamespace(model="mymodel:latest")])
    monkeypatch.setattr(ollama.Client, "list", lambda self: listing)
    OllamaClient("http://x", "mymodel", 0.8, 4096).preflight()


def test_generate_passes_schema_and_options(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = {}

    def fake_chat(self, **kwargs):  # noqa: ANN001
        seen.update(kwargs)
        return SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))

    monkeypatch.setattr(ollama.Client, "chat", fake_chat)
    out = _client().generate([{"role": "user", "content": "hi"}], {"type": "object"})
    assert out == '{"ok": true}'
    assert seen["model"] == "mymodel:7b"
    assert seen["format"] == {"type": "object"}
    assert seen["options"] == {"temperature": 0.8, "num_ctx": 4096}


def test_think_omitted_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = {}

    def fake_chat(self, **kwargs):  # noqa: ANN001
        seen.update(kwargs)
        return SimpleNamespace(message=SimpleNamespace(content="{}"))

    monkeypatch.setattr(ollama.Client, "chat", fake_chat)
    _client().generate([{"role": "user", "content": "x"}])
    assert "think" not in seen


def test_think_false_passed_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = {}

    def fake_chat(self, **kwargs):  # noqa: ANN001
        seen.update(kwargs)
        return SimpleNamespace(message=SimpleNamespace(content="{}"))

    monkeypatch.setattr(ollama.Client, "chat", fake_chat)
    OllamaClient("http://x", "qwen3:30b-a3b", 0.8, 4096, think=False).generate([])
    assert seen["think"] is False


def test_think_retried_without_flag_if_model_rejects_it(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fake_chat(self, **kwargs):  # noqa: ANN001
        calls.append(dict(kwargs))
        if "think" in kwargs:
            raise ollama.ResponseError('"gemma3:27b" does not support thinking')
        return SimpleNamespace(message=SimpleNamespace(content="{}"))

    monkeypatch.setattr(ollama.Client, "chat", fake_chat)
    client = OllamaClient("http://x", "gemma3:27b", 0.8, 4096, think=False)
    assert client.generate([]) == "{}"
    assert client.generate([]) == "{}"
    assert ["think" in c for c in calls] == [True, False, False]
