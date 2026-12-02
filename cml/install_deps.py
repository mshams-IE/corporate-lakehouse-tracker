"""Manual reinstall of Python dependencies (AMP launch uses cml/bootstrap_amp.py)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")])
print("Dependencies installed. For install + migrations, run: python cml/bootstrap_amp.py")