from fastapi import APIRouter

from app.api import (
    ai_analysis,
    alerts,
    baselines,
    environments,
    health,
    projects,
    reports,
    runs,
    scenarios,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(projects.router, tags=["projects"])
api_router.include_router(environments.router, tags=["environments"])
api_router.include_router(scenarios.router, tags=["scenarios"])
api_router.include_router(runs.router, tags=["runs"])
api_router.include_router(baselines.router, tags=["baselines"])
api_router.include_router(reports.router, tags=["reports"])
api_router.include_router(ai_analysis.router, tags=["ai-analysis"])
api_router.include_router(alerts.router, tags=["alerts"])
