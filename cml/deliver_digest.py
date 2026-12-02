import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.bootstrap import init_db
from app.database import SessionLocal
from app.services.reports_builder import digest_html
from app.services.excel_io import export_xlsx
from app.config import get_settings

init_db()
db = SessionLocal()
settings = get_settings()
out = settings.tracker_data_dir / "reports" / "outbox" / "latest"
out.mkdir(parents=True, exist_ok=True)
(out / "digest.html").write_text(digest_html(db), encoding="utf-8")
(out / "portfolio.xlsx").write_bytes(export_xlsx(db))
db.close()
print(f"Digest written to {out}")