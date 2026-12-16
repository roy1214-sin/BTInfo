"""安装向导路由。

- GET  /setup              安装向导页面（五步可视化界面，展示当前步骤 / 锁定状态）
- POST /setup/admin        步骤 A：管理员账号
- POST /setup/mysql        步骤 B：MySQL 连接（真实连接测试）
- POST /setup/mysql/test   仅做连接测试，不推进
- POST /setup/libtorrent   步骤 C：libtorrent 启动必需项
- POST /setup/user_quota   步骤 D：普通用户组配额
- POST /setup/admin_quota  步骤 E：管理员组配额（提交成功后完成安装）
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Body
from fastapi.responses import HTMLResponse, JSONResponse

from ..services import persistence
from ..services.setup_service import SetupError, setup_state
from ..services import mysql_tester

router = APIRouter(prefix="/setup", tags=["setup"])

# 自包含向导页面模板（内联 CSS/JS，无需外部静态资源，安装未完成时可在白名单内直接访问）
_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "setup.html"

_FALLBACK_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>BTInfo 安装向导</title></head>
<body style="font-family:Microsoft YaHei,Arial;max-width:720px;margin:40px auto;">
<h1>BTInfo 安装向导</h1>
<p>向导界面模板缺失，请检查 app/templates/setup.html。</p>
</body></html>"""


def _page(status_code: int = 200) -> HTMLResponse:
    """渲染安装向导页面。

    未完成时返回 200，引导用户按步骤填写；已完成锁定时返回 403（保留验收断言），
    页面自身会展示“安装完成”状态。初始状态经 __SETUP_STATE__ 占位注入，避免首屏闪烁。
    """
    snap = setup_state.snapshot()
    try:
        template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    except OSError:
        return HTMLResponse(content=_FALLBACK_HTML, status_code=status_code)

    html = template.replace("__SETUP_STATE__", json.dumps(snap, ensure_ascii=False))
    code = 403 if snap["locked"] else status_code
    return HTMLResponse(content=html, status_code=code)


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def setup_page() -> HTMLResponse:
    return _page()


@router.get("/state")
async def setup_state_view() -> JSONResponse:
    return JSONResponse(setup_state.snapshot())


@router.post("/admin")
async def submit_admin(payload: dict = Body(default_factory=dict)) -> JSONResponse:
    result = setup_state.submit_admin(payload)
    return JSONResponse(result)


@router.post("/mysql/test")
async def test_mysql(payload: dict = Body(default_factory=dict)) -> JSONResponse:
    ok, msg = mysql_tester.require_fields(
        {k: payload.get(k) for k in ("host", "port", "database", "user", "password")},
        {"host": "主机", "port": "端口", "database": "数据库名", "user": "用户名", "password": "密码"},
    )
    if not ok:
        raise SetupError(msg, status_code=400)
    try:
        port = int(payload["port"])
    except (TypeError, ValueError):
        raise SetupError("端口必须是数字。", status_code=400, field="port")
    result = await mysql_tester.test_connection(
        host=str(payload["host"]).strip(),
        port=port,
        database=str(payload["database"]).strip(),
        user=str(payload["user"]).strip(),
        password=str(payload["password"]),
    )
    if not result.ok:
        raise SetupError(f"MySQL 连接测试未通过：{result.message}", status_code=400, field="mysql")
    return JSONResponse({"ok": True, "message": result.message, "version": result.version})


@router.post("/mysql")
async def submit_mysql(payload: dict = Body(default_factory=dict)) -> JSONResponse:
    result = await setup_state.submit_mysql(payload)
    return JSONResponse(result)


@router.post("/libtorrent")
async def submit_libtorrent(payload: dict = Body(default_factory=dict)) -> JSONResponse:
    result = setup_state.submit_libtorrent(payload)
    return JSONResponse(result)


@router.post("/user_quota")
async def submit_user_quota(payload: dict = Body(default_factory=dict)) -> JSONResponse:
    result = setup_state.submit_user_quota(payload)
    return JSONResponse(result)


@router.post("/admin_quota")
async def submit_admin_quota(payload: dict = Body(default_factory=dict)) -> JSONResponse:
    result = setup_state.submit_admin_quota(payload)
    # 完成安装：写数据库、启动 libtorrent、落盘配置并锁定
    setup_state.validate_complete_ready()
    final = await persistence.finalize(setup_state)
    return JSONResponse(
        {
            "ok": True,
            "step": "done",
            "message": "安装完成，系统已就绪并锁定安装向导。",
            "completed_at": final["completed_at"],
        }
    )
