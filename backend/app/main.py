from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from app.ai.inference import InferenceError
from app.bootstrap import init_db
from app.monitor import service as live_monitor
from app.routers import api_router
from app.scheduler import start_scheduler, stop_scheduler

STATIC = (Path(__file__).parent / "static").resolve()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    start_scheduler()
    live_monitor.start()  # does nothing unless TRACKER_LIVE_MONITORING is on
    yield
    live_monitor.stop()
    stop_scheduler()


app = FastAPI(title="AI Use Case Command Center", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(InferenceError)
async def inference_error_handler(_request: Request, exc: InferenceError):
    status = exc.status if 400 <= exc.status < 600 else 502
    return JSONResponse({"detail": str(exc), "ai": True}, status_code=status)


@app.middleware("http")
async def no_store_api(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


app.include_router(api_router)


@app.get("/healthz")
def healthz():
    return {"ok": True}


def _static_file(relative: str) -> Path | None:
    """Resolve a requested path inside the static directory only."""
    if not relative:
        return None
    candidate = (STATIC / relative).resolve()
    if candidate.is_relative_to(STATIC) and candidate.is_file():
        return candidate
    return None


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(404)
    target = _static_file(full_path)
    if target:
        headers = {"Cache-Control": "public, max-age=31536000, immutable"} if full_path.startswith("assets/") else {"Cache-Control": "no-cache"}
        return FileResponse(target, headers=headers)
    index = STATIC / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    raise HTTPException(404, "Frontend not built. Run npm run build in frontend/.")
