import asyncio
from unittest.mock import patch

import importlib.util
from pathlib import Path


def _load_start_app():
    path = Path(__file__).resolve().parents[1] / "cml" / "start_app.py"
    spec = importlib.util.spec_from_file_location("start_app_under_test", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # Load only definitions; main() at module level would start the server.
    source = path.read_text()
    trimmed = source.rsplit("\nmain()", 1)[0]
    exec(compile(trimmed, str(path), "exec"), mod.__dict__)
    return mod


def test_should_use_subprocess_in_ipython():
    mod = _load_start_app()
    with patch.object(mod, "_has_running_event_loop", return_value=False):
        with patch.object(mod, "_in_ipython_session", return_value=True):
            assert mod._should_run_uvicorn_subprocess() is True


def test_should_use_inline_for_plain_python():
    mod = _load_start_app()
    with patch.object(mod, "_has_running_event_loop", return_value=False):
        with patch.object(mod, "_in_ipython_session", return_value=False):
            assert mod._should_run_uvicorn_subprocess() is False


def test_should_use_subprocess_when_loop_running():
    mod = _load_start_app()
    with patch.object(mod, "_has_running_event_loop", return_value=True):
        with patch.object(mod, "_in_ipython_session", return_value=False):
            assert mod._should_run_uvicorn_subprocess() is True