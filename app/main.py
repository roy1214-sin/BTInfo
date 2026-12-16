"""FastAPI 应用入口。

- 全局中间件：安装未完成时，除向导路由与静态资源外，所有请求 302 重定向到 /setup。
- 安装完成后启动数据库引擎与 libtorrent 会话。
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import bootstrap, models  # noqa: F401  确保业务模型注册
from .config import app_config
from .db import database
from .errors import ApiError
from .routers import (
    admin,
    admin_sys,
    announcements,
    auth,
    comment,
    invitations,
    magnet,
    pages,
    records,
    seeds,
    setup,
    spa,
)
from .services import libtorrent_service, settings_service, tracker_service
from .services.setup_service import SetupError

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

# 安装未完成时放行的路径前缀
_ALLOW_PREFIXES = ("/setup", "/static")
_ALLOW_EXACT = ("/favicon.ico", "/api/health")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 若此前已完成安装，启动时恢复数据库连接与 libtorrent 会话
    if app_config.completed:
        try:
            if app_config.mysql:
                database.init(app_config.mysql)
                # 确保业务表与内置用户组就绪（幂等）
                await bootstrap.ensure_schema_and_seed()
            if app_config.libtorrent:
                libtorrent_service.init_global_session(
                    connections_limit=int(app_config.libtorrent["connections_limit"]),
                    listen_interfaces=app_config.libtorrent["listen_interfaces"],
                )
            if database.ready:
                async with database.sessionmaker() as s:
                    interval = await settings_service.get_setting(
                        s, settings_service.TRACKER_REFRESH_INTERVAL
                    )
                tracker_service.start_scheduler(int(interval or 86400))
        except Exception:  # noqa: BLE001
            pass
    yield
    tracker_service.shutdown_scheduler()
    await database.dispose()


app = FastAPI(title="BTInfo", version="0.1.0", lifespan=lifespan)


@app.exception_handler(SetupError)
async def _setup_error_handler(request: Request, exc: SetupError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict())


@app.exception_handler(ApiError)
async def _api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict())


@app.middleware("http")
async def setup_guard(request: Request, call_next):
    path = request.url.path
    if not app_config.completed:
        if path.startswith(_ALLOW_PREFIXES) or path in _ALLOW_EXACT:
            return await call_next(request)
        return RedirectResponse(url="/setup", status_code=302)
    return await call_next(request)


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(setup.router)
app.include_router(pages.router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(invitations.router)
app.include_router(records.router)
app.include_router(magnet.router)
app.include_router(admin_sys.router)
app.include_router(seeds.router)
app.include_router(comment.router)
app.include_router(comment.admin_router)
app.include_router(announcements.router)
app.include_router(announcements.admin_router)
# SPA 回退必须最后注册，避免吞掉上方所有 API 路由
app.include_router(spa.router)
