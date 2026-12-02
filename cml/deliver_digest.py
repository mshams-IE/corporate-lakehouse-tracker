"""Weekly digest delivery check.

The application renders the digest, workbook and deck into data/reports/outbox/latest/ every Monday.
This job never opens the database. It verifies those files are fresh and fails loudly if not, so the
Job's success email (with the files attached, see cml/configure_jobs.py) is only sent for a real digest.
"""

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("TRACKER_DATA_DIR", "data"))
OUTBOX = (DATA if DATA.is_absolute() else ROOT / DATA) / "reports" / "outbox" / "latest"
EXPECTED = ("digest.html", "portfolio.xlsx", "steerco.pptx")
MAX_AGE_HOURS = int(os.environ.get("DIGEST_MAX_AGE_HOURS", "72"))

problems = []
for name in EXPECTED:
    path = OUTBOX / name
    if not path.is_file():
        problems.append(f"missing {path}")
    elif time.time() - path.stat().st_mtime > MAX_AGE_HOURS * 3600:
        problems.append(f"{path} is older than {MAX_AGE_HOURS} hours")

if problems:
    print("Digest is not ready:\n  " + "\n  ".join(problems), file=sys.stderr)
    sys.exit(1)
for name in EXPECTED:
    print(f"ready: {OUTBOX / name} ({(OUTBOX / name).stat().st_size} bytes)")
