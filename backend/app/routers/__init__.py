from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.routers import architecture, branding, copilot, imports, monitor, platform, report_templates, reports, settings, team, today, usecases

api_router = APIRouter(prefix="/api", dependencies=[Depends(get_current_user)])
for module in (settings, branding, usecases, today, copilot, reports, report_templates, team, architecture, imports, platform, monitor):
    api_router.include_router(module.router)
