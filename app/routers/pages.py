"""普通业务 API 页面。

SPA 入口与前端路由回退由 ``app/routers/spa.py`` 统一提供；本模块仅保留
``/api/status`` 与 ``/api/health``（安装向导与健康检查依赖）。
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..config import app_config
from ..services import libtorrent_service

router = APIRouter(tags=["pages"])


@router.get("/api/status")
async def status() -> JSONResponse:
    return JSONResponse(
        {
            "app": "BTInfo",
            "setup_completed": app_config.completed,
            "libtorrent": libtorrent_service.session_status(),
        }
    )


@router.get("/api/health")
async def health() -> JSONResponse:
    return JSONResponse({"status": "ok"})
