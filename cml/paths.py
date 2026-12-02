"""Resolve the AMP project root when jobs run as `python script.py` or inside a Workbench session (no __file__)."""

from __future__ import annotations

import os
from pathlib import Path


def project_root() -> Path:
    """Return the repo root (directory that contains requirements.txt and cml/)."""
    env_root = os.environ.get("CDSW_WORKING_DIRECTORY", "").strip()
    if env_root:
        p = Path(env_root).resolve()
        if (p / "requirements.txt").is_file():
            return p

    try:
        here = Path(__file__).resolve()
        root = here.parents[1]
        if (root / "requirements.txt").is_file() and (root / "cml").is_dir():
            return root
    except NameError:
        pass

    for candidate in (Path.cwd(), *Path.cwd().parents):
        if (candidate / "requirements.txt").is_file() and (candidate / "backend" / "app").is_dir():
            return candidate

    raise SystemExit(
        "Could not find the project root (requirements.txt). "
        "Run from the AMP project directory or set CDSW_WORKING_DIRECTORY."
    )