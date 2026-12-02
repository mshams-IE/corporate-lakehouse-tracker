"""Start the FastAPI app for AMP (CLI) or Workbench session kernels (subprocess)."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

_cml = next(
    (p for p in (Path.cwd() / "cml", Path.cwd()) if (p / "paths.py").is_file()),
    Path.cwd() / "cml",
)
if str(_cml) not in sys.path:
    sys.path.insert(0, str(_cml))
from paths import project_root


def _in_ipython_session() -> bool:
    try:
        from IPython import get_ipython

        return get_ipython() is not None
    except ImportError:
        return False


def _has_running_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def _should_run_uvicorn_subprocess() -> bool:
    """Workbench often runs start_application like a notebook cell (loop already running)."""
    return _has_running_event_loop() or _in_ipython_session()


def _app_port() -> int:
    return int(os.environ.get("CDSW_APP_PORT", os.environ.get("PORT", "4187")))


def _run_uvicorn_subprocess(root: Path, port: int) -> None:
    backend = root / "backend"
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--app-dir",
        str(backend),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    print(f"Starting uvicorn in a new process (session event loop): {' '.join(cmd)}", flush=True)
    subprocess.check_call(cmd, cwd=str(root), env=os.environ.copy())


def _run_uvicorn_inline(port: int) -> None:
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=port, workers=1)


def main() -> None:
    root = project_root()
    sys.path.insert(0, str(root / "backend"))
    os.chdir(root)
    port = _app_port()
    if _should_run_uvicorn_subprocess():
        _run_uvicorn_subprocess(root, port)
    else:
        _run_uvicorn_inline(port)


# Workbench executes this file like a session script (not always as __main__).
main()