"""管理后台：磁力链超时、Tracker 刷新配置、DHT 分层配置。"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_admin, get_db
from ..errors import ApiError
from ..models import User
from ..services import audit_service, dht_service, settings_service, tracker_service

router = APIRouter(prefix="/admin", tags=["admin-system"])


# --------------------------------------------------------------- 磁力链超时
@router.get("/magnet-settings")
async def get_magnet_settings(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    timeout = await settings_service.get_setting(session, settings_service.MAGNET_FETCH_TIMEOUT)
    return JSONResponse({"ok": True, "settings": {"timeout_seconds": timeout}})


@router.put("/magnet-settings")
async def update_magnet_settings(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    if "timeout_seconds" not in payload:
        raise ApiError("timeout_seconds 必填", status_code=400, field="timeout_seconds")
    try:
        timeout = int(payload["timeout_seconds"])
    except (TypeError, ValueError):
        raise ApiError("timeout_seconds 需为整数", status_code=400, field="timeout_seconds")
    if timeout <= 0:
        raise ApiError("timeout_seconds 必须大于 0", status_code=400, field="timeout_seconds")
    await settings_service.set_setting(session, settings_service.MAGNET_FETCH_TIMEOUT, timeout)
    audit_service.add_log(session, admin, "update_magnet_settings", "settings", "magnet_timeout", f"timeout_seconds={timeout}")
    await session.commit()
    return JSONResponse({"ok": True, "message": "磁力链超时已更新", "settings": {"timeout_seconds": timeout}})


# --------------------------------------------------------------- Tracker 配置
@router.get("/tracker-config")
async def get_tracker_config(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    pool = await tracker_service.list_pool(session)
    return JSONResponse({
        "ok": True,
        "settings": {
            "source_url": await settings_service.get_setting(session, settings_service.TRACKER_SOURCE_URL),
            "parse_format": await settings_service.get_setting(session, settings_service.TRACKER_PARSE_FORMAT),
            "refresh_interval": await settings_service.get_setting(session, settings_service.TRACKER_REFRESH_INTERVAL),
            "valid_formats": list(tracker_service.VALID_FORMATS),
            "pool_count": len(pool),
        },
    })


@router.put("/tracker-config")
async def update_tracker_config(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    if "source_url" in payload:
        await settings_service.set_setting(session, settings_service.TRACKER_SOURCE_URL, str(payload["source_url"]).strip())
    if "parse_format" in payload:
        fmt = payload["parse_format"]
        if fmt not in tracker_service.VALID_FORMATS:
            raise ApiError(f"parse_format 仅支持 {', '.join(tracker_service.VALID_FORMATS)}", status_code=400, field="parse_format")
        await settings_service.set_setting(session, settings_service.TRACKER_PARSE_FORMAT, fmt)
    if "refresh_interval" in payload:
        try:
            interval = int(payload["refresh_interval"])
        except (TypeError, ValueError):
            raise ApiError("refresh_interval 需为整数秒", status_code=400, field="refresh_interval")
        if interval <= 0:
            raise ApiError("refresh_interval 必须大于 0", status_code=400, field="refresh_interval")
        await settings_service.set_setting(session, settings_service.TRACKER_REFRESH_INTERVAL, interval)
        tracker_service.reschedule(interval)
    audit_service.add_log(session, admin, "update_tracker_config", "settings", "tracker", str(payload))
    await session.commit()
    return JSONResponse({"ok": True, "message": "Tracker 配置已更新"})


@router.post("/trackers/refresh")
async def manual_refresh(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    url = await settings_service.get_setting(session, settings_service.TRACKER_SOURCE_URL) or ""
    fmt = await settings_service.get_setting(session, settings_service.TRACKER_PARSE_FORMAT) or "lines"
    result = await tracker_service.refresh(session, url, fmt)
    audit_service.add_log(
        session, admin, "tracker_refresh", "tracker", "pool",
        f"ok={result['ok']} before={result['before']} after={result['after']} added={result['added']} err={result.get('error')}",
    )
    await session.commit()
    return JSONResponse({"ok": result["ok"], "result": result})


@router.get("/trackers")
async def list_trackers(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    pool = await tracker_service.list_pool(session)
    return JSONResponse({
        "ok": True,
        "count": len(pool),
        "trackers": [{"id": t.id, "url": t.url, "source": t.source} for t in pool],
    })


# --------------------------------------------------------------- DHT 配置
@router.get("/dht-config")
async def get_dht_config(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    effective = await dht_service.get_effective(session)
    return JSONResponse({"ok": True, "config": dht_service.schema_response(effective)})


@router.put("/dht-config")
async def update_dht_config(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    effective = await dht_service.save_and_apply(session, payload)
    audit_service.add_log(session, admin, "update_dht_config", "config", "dht", str(payload))
    await session.commit()
    return JSONResponse({"ok": True, "message": "DHT 配置已更新并应用到会话", "values": effective})
