import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app.ai.inference import (
    _completion_shape_hint,
    _extract_completion_text,
    bearer_token,
    complete,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_bearer_token_prefers_env(tmp_path, monkeypatch):
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("CDP_TOKEN", "test-token")
    monkeypatch.setenv("CAII_JWT_PATH", str(tmp_path / "missing"))
    assert bearer_token() == "test-token"


@pytest.mark.asyncio
async def test_complete_mock(monkeypatch):
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("CAII_BASE_URL", "https://example/v1")
    monkeypatch.setenv("CAII_MODEL", "test-model")
    monkeypatch.setenv("CDP_TOKEN", "tok")

    class FakeResp:
        status_code = 200
        def json(self):
            return {"choices": [{"message": {"content": "OK"}}]}
        @property
        def is_success(self):
            return True

    class FakeClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            pass
        async def post(self, *a, **k):
            return FakeResp()

    with patch("app.ai.inference.httpx.AsyncClient", return_value=FakeClient()):
        text = await complete([{"role": "user", "content": "hi"}])
        assert text == "OK"


def test_extract_completion_text_content_parts_fixture():
    payload = json.loads((FIXTURES / "caii_content_parts_completion.json").read_text())
    assert _extract_completion_text(payload["choices"][0]) == "OK"


def test_extract_completion_text_reasoning_when_content_empty():
    payload = json.loads((FIXTURES / "caii_nemotron_completion.json").read_text())
    choice = payload["choices"][0]
    assert choice["message"]["content"] == ""
    assert "OK" in _extract_completion_text(choice)
    assert "reasoning" in _completion_shape_hint(payload).lower() or "reasoning_content" in _completion_shape_hint(payload)


def test_extract_completion_text_legacy_text_field():
    assert _extract_completion_text({"text": "hello"}) == "hello"


def test_extract_completion_text_stream_delta_reasoning():
    chunk = {"delta": {"reasoning_content": "partial", "content": ""}}
    assert _extract_completion_text(chunk) == "partial"


@pytest.mark.asyncio
async def test_complete_accepts_reasoning_only_response(monkeypatch):
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("CAII_BASE_URL", "https://example/v1")
    monkeypatch.setenv("CAII_MODEL", "goes---nemotron-3-super-120b")
    monkeypatch.setenv("CDP_TOKEN", "tok")

    body = json.loads((FIXTURES / "caii_nemotron_completion.json").read_text())
    body["choices"][0]["message"]["reasoning_content"] = "OK"

    class FakeResp:
        status_code = 200

        def json(self):
            return body

        @property
        def is_success(self):
            return True

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def post(self, *a, **k):
            return FakeResp()

    with patch("app.ai.inference.httpx.AsyncClient", return_value=FakeClient()):
        text = await complete([{"role": "user", "content": "hi"}])
        assert text == "OK"


@pytest.mark.asyncio
async def test_complete_empty_reports_shape_hint(monkeypatch):
    from app.ai.inference import InferenceError
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("CAII_BASE_URL", "https://example/v1")
    monkeypatch.setenv("CAII_MODEL", "test-model")
    monkeypatch.setenv("CDP_TOKEN", "tok")

    class FakeResp:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"role": "assistant", "content": ""}}]}

        @property
        def is_success(self):
            return True

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def post(self, *a, **k):
            return FakeResp()

    with patch("app.ai.inference.httpx.AsyncClient", return_value=FakeClient()):
        with pytest.raises(InferenceError) as exc:
            await complete([{"role": "user", "content": "hi"}])
        assert "Empty completion" in str(exc.value)
        assert "message keys" in str(exc.value)

def test_reasoning_tags_are_split_from_the_answer_in_any_form():
    from app.ai.inference import _ThinkTagSplitter, strip_reasoning

    def run(chunks):
        sp = _ThinkTagSplitter()
        parts = [p for c in chunks for p in sp.feed(c)] + sp.flush()
        return "".join(t for k, t in parts if k == "answer"), "".join(t for k, t in parts if k == "reasoning")

    answer, reasoning = run(["<mm:", "think>The user said hi.</mm:th", "ink>Hi! ", "Welcome."])
    assert answer == "Hi! Welcome." and reasoning == "The user said hi."
    assert run(["<THINKING>x</THINKING>ok"]) == ("ok", "x")
    assert run(["plan first</think>Answer"]) == ("Answer", "plan first")
    assert run(["a < b and c<d"]) == ("a < b and c<d", "")
    assert strip_reasoning("<mm:think>hidden</mm:think>Hi!") == "Hi!"
    assert strip_reasoning("half a thought</think>Hi!") == "Hi!"
    assert strip_reasoning("Use <b>bold</b> text") == "Use <b>bold</b> text"
