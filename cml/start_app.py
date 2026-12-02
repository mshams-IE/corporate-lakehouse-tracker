import os
import sys
from pathlib import Path

_cml = next(
    (p for p in (Path.cwd() / "cml", Path.cwd()) if (p / "paths.py").is_file()),
    Path.cwd() / "cml",
)
if str(_cml) not in sys.path:
    sys.path.insert(0, str(_cml))
from paths import project_root

root = project_root()
sys.path.insert(0, str(root / "backend"))
os.chdir(root)

import uvicorn

port = int(os.environ.get("CDSW_APP_PORT", os.environ.get("PORT", "4187")))
uvicorn.run("app.main:app", host="127.0.0.1", port=port, workers=1)