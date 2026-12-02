import json
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.inference import bearer_token, complete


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