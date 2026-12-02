"""One-shot AMP bootstrap: pip install, verify UI bundle, migrate database."""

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


def main() -> None:
    root = project_root()
    static = root / "backend" / "app" / "static" / "index.html"
    req = root / "requirements.txt"
    if not static.is_file():
        sys.exit(
            "Missing UI bundle (backend/app/static/index.html). "
            "Import a release that includes the committed frontend build, not source-only."
        )
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", "pip"], stdout=subprocess.DEVNULL)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(req)])
    sys.path.insert(0, str(root / "backend"))
    from app.bootstrap import init_db  # noqa: E402

    init_db()
    print("Bootstrap complete: dependencies installed, database migrated, lifecycle defaults ready.")
    print(f"UI bundle: {static.relative_to(root)}")


if __name__ == "__main__":
    main()