from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.bootstrap import init_db, load_demo_if_empty
from app.database import SessionLocal
from app.routers import api
from app.scheduler import start_scheduler

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        load_demo_if_empty(db)
    finally:
        db.close()
    start_scheduler()
    yield


app = FastAPI(title="Corporate Lakehouse Command Center", lifespan=lifespan)
app.include_router(api.router)


if STATIC.exists():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api"):
            raise HTTPException(404)
        target = STATIC / full_path
        if target.is_file():
            return FileResponse(target)
        index = STATIC / "index.html"
        if index.exists():
            return FileResponse(index)
        raise HTTPException(404, "Frontend not built. Run npm run build in frontend/.")
else:

    @app.get("/")
    def root():
        return {"message": "API running. Build frontend into backend/app/static."}