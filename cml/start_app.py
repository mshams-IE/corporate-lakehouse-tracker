import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT)

import uvicorn

port = int(os.environ.get("CDSW_APP_PORT", os.environ.get("PORT", "4187")))
uvicorn.run("app.main:app", host="127.0.0.1", port=port, workers=1)