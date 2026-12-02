"""One-shot AMP bootstrap: pip install, verify UI bundle, migrate database."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "backend" / "app" / "static" / "index.html"
REQ = ROOT / "requirements.txt"


def main() -> None:
    if not STATIC.is_file():
        sys.exit(
            "Missing UI bundle (backend/app/static/index.html). "
            "Import a release that includes the committed frontend build, not source-only."
        )
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", "pip"], stdout=subprocess.DEVNULL)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(REQ)])
    sys.path.insert(0, str(ROOT / "backend"))
    from app.bootstrap import init_db  # noqa: E402

    init_db()
    print("Bootstrap complete: dependencies installed, database migrated, lifecycle defaults ready.")
    print(f"UI bundle: {STATIC.relative_to(ROOT)}")


if __name__ == "__main__":
    main()