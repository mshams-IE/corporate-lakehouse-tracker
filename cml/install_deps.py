"""Manual reinstall of Python dependencies (AMP launch uses cml/bootstrap_amp.py)."""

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

subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(project_root() / "requirements.txt")])
print("Dependencies installed. For install + migrations, run: python cml/bootstrap_amp.py")