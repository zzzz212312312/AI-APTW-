import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import setup_logging

settings = get_settings()
setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("%s %s 启动完成", settings.app_name, settings.app_version)
    yield


app = FastAPI(
    title=settings.app_name, version=settings.app_version, lifespan=lifespan
)
register_exception_handlers(app)
app.include_router(api_router, prefix="/api")


@app.middleware("http")
async def api_no_store(request, call_next):
    """接口响应禁止浏览器缓存，避免上传/状态变更后拿到旧数据。"""
    response = await call_next(request)
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response
