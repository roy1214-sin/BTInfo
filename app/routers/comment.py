"""评论反向代理路由 + 评论 URL 模板配置（子任务 ④）。

- GET  /api/comment-proxy?infohash=...   前端 iframe 指向此路由（不直连目标站）
- GET  /api/comment-proxy/asset?url=...  代理页面内相对静态资源
- GET/PUT /admin/comment-settings        全局唯一评论 URL 模板配置

评论加载失败只影响评论区域（返回降级页），不影响种子文件树/tracker/下载。
"""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_admin, get_db
from ..errors import ApiError, AuthError, ForbiddenError
from ..models import Record, User
from ..services import auth_service, comment_proxy, quota_service, settings_service

router = APIRouter(prefix="/api/comment-proxy", tags=["comment-proxy"])
admin_router = APIRouter(prefix="/admin", tags=["admin-comment"])


async def _user_from_request(request: Request, session: AsyncSession) -> User:
    token = ""
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        token = header[len("Bearer "):].strip()
    if not token:
        token = request.query_params.get("token", "")
    if not token:
        raise AuthError()
    return await auth_service.authenticate(session, token)


async def _template_origin(session: AsyncSession) -> str:
    template = await settings_service.get_setting(session, settings_service.COMMENT_URL_TEMPLATE)
    template = template or settings_service.DEFAULT_COMMENT_URL_TEMPLATE
    base = template.split("{infohash}")[0]
    p = urlsplit(base)
    return f"{p.scheme}://{p.netloc}"


def _origin_of(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


@router.get("")
async def comment_page(request: Request, infohash: str = "", session: AsyncSession = Depends(get_db)) -> HTMLResponse:
    user = await _user_from_request(request, session)

    # 发起加载前检查配额（按次数）；成功/失败是否扣次按 ② 的策略
    group = await quota_service.get_group_for_user(session, user)
    default_policy = await settings_service.get_comment_view_default_policy(session)
    policy, _source = quota_service.resolve_comment_policy(user, group, default_policy)
    await quota_service.enforce_create(session, user, group, "comment_view", amount=1)

    template = await settings_service.get_setting(session, settings_service.COMMENT_URL_TEMPLATE)
    template = template or settings_service.DEFAULT_COMMENT_URL_TEMPLATE
    target = comment_proxy.build_target_url(template, infohash)

    try:
        _status, headers, text = await comment_proxy.fetch_page(target)
        html = comment_proxy.rewrite_html(text, target)
        resp_headers = comment_proxy.sanitize_headers(headers)
        success = True
    except Exception:  # noqa: BLE001  目标不可达/代理失败 -> 降级，不影响其他功能
        html = comment_proxy.degraded_html()
        resp_headers = {}
        success = False

    consume = success or policy == "always"
    consumed = False
    if consume:
        session.add(Record(user_id=user.id, record_type="comment_view", title=infohash[:250], size_bytes=0))
        await session.commit()
        consumed = True

    resp_headers["X-BTInfo-Comment-Proxy"] = "1"
    resp_headers["X-BTInfo-Comment-Status"] = "ok" if success else "degraded"
    return HTMLResponse(content=html, headers=resp_headers)


@router.get("/asset")
async def comment_asset(url: str = "", session: AsyncSession = Depends(get_db)) -> Response:
    if not url:
        raise ApiError("缺少 url 参数", status_code=400, field="url")
    allowed = await _template_origin(session)
    if allowed and _origin_of(url) != allowed:
        raise ForbiddenError("仅允许代理评论目标站同源资源")
    try:
        _status, headers, content = await comment_proxy.fetch_asset(url)
    except Exception:  # noqa: BLE001
        return Response(content=b"", status_code=502)
    return Response(content=content, headers=headers)


# --------------------------------------------------------------- 全局模板配置
@admin_router.get("/comment-settings")
async def get_comment_settings(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    current = await settings_service.get_setting(session, settings_service.COMMENT_URL_TEMPLATE)
    return JSONResponse(
        {
            "ok": True,
            "settings": {
                "url_template": current or settings_service.DEFAULT_COMMENT_URL_TEMPLATE,
                "default_template": settings_service.DEFAULT_COMMENT_URL_TEMPLATE,
            },
        }
    )


@admin_router.put("/comment-settings")
async def update_comment_settings(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    if "url_template" not in payload:
        raise ApiError("url_template 必填", status_code=400, field="url_template")
    tpl = str(payload.get("url_template") or "").strip()
    if not tpl:
        raise ApiError("url_template 不能为空", status_code=400, field="url_template")
    if "{infohash}" not in tpl:
        raise ApiError("url_template 必须包含 {infohash} 占位符", status_code=400, field="url_template")
    await settings_service.set_setting(session, settings_service.COMMENT_URL_TEMPLATE, tpl)
    await session.commit()
    return JSONResponse({"ok": True, "message": "评论 URL 模板已更新", "url_template": tpl})


@admin_router.post("/comment-settings/test")
async def test_comment_settings(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    """用当前（或请求体传入）模板实际拉一次目标站，返回成功/失败与原因；失败不抛 500。"""
    tpl = str(payload.get("url_template") or "").strip()
    if not tpl:
        tpl = await settings_service.get_setting(session, settings_service.COMMENT_URL_TEMPLATE)
        tpl = tpl or settings_service.DEFAULT_COMMENT_URL_TEMPLATE
    if "{infohash}" not in tpl:
        return JSONResponse({"ok": False, "message": "模板必须包含 {infohash} 占位符", "target": None})
    infohash = str(payload.get("infohash") or "0123456789abcdef0123456789abcdef01234567").strip()
    target = comment_proxy.build_target_url(tpl, infohash)
    try:
        status, _headers, text = await comment_proxy.fetch_page(target, timeout=8.0)
        return JSONResponse({
            "ok": True,
            "status": status,
            "target": target,
            "message": f"代理成功：HTTP {status}，返回 {len(text)} 字节",
        })
    except Exception as exc:  # noqa: BLE001  失败返回可读提示，不抛 500
        return JSONResponse({
            "ok": False,
            "target": target,
            "message": f"评论模板测试失败：{type(exc).__name__}: {exc}",
        })
