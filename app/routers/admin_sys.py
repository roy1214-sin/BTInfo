"""管理后台：磁力链超时、Tracker 刷新配置、DHT 分层配置。"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_admin, get_db
from ..errors import ApiError, NotFoundError
from ..models import TrackerSource, User
from ..services import audit_service, dht_bootstrap_service, dht_service, settings_service, tracker_service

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


# --------------------------------------------------------------- 磁力转种 · 网络高级选项
@router.get("/magnet-network-settings")
async def get_magnet_network_settings(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    net = await settings_service.get_magnet_network_settings(session)
    return JSONResponse({"ok": True, "settings": net})


@router.put("/magnet-network-settings")
async def update_magnet_network_settings(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    bool_fields = {
        "force_tcp": settings_service.MAGNET_FORCE_TCP,
        "protocol_encryption": settings_service.MAGNET_PROTOCOL_ENCRYPTION,
        "auto_retry": settings_service.MAGNET_AUTO_RETRY,
        "adaptive_timeout": settings_service.MAGNET_ADAPTIVE_TIMEOUT,
    }
    for api_key, skey in bool_fields.items():
        if api_key in payload:
            raw = payload[api_key]
            if isinstance(raw, str):
                raw = raw.strip().lower() in ("1", "true", "yes", "on")
            await settings_service.set_setting(session, skey, bool(raw))
    if "retry_count" in payload:
        try:
            retry_count = int(payload["retry_count"])
        except (TypeError, ValueError):
            raise ApiError("retry_count 需为整数", status_code=400, field="retry_count")
        if retry_count < 0:
            raise ApiError("retry_count 不能为负数", status_code=400, field="retry_count")
        await settings_service.set_setting(session, settings_service.MAGNET_RETRY_COUNT, retry_count)
    audit_service.add_log(session, admin, "update_magnet_network_settings", "settings", "magnet_network", str(payload))
    await session.commit()

    net = await settings_service.get_magnet_network_settings(session)
    # 热应用到已存在的转换会话（若已创建），未创建的会话在下次转换时读取最新设置
    try:
        from ..services import magnet_service

        ses = magnet_service.peek_conversion_session()
        if ses is not None:
            magnet_service.apply_network_settings(ses, net)
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse({"ok": True, "message": "网络高级选项已更新", "settings": net})


# --------------------------------------------------------------- Tracker 配置
@router.get("/tracker-config")
async def get_tracker_config(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    await tracker_service.ensure_legacy_source(session)
    await session.commit()
    sources = await tracker_service.list_sources(session)
    effective = await tracker_service.get_effective_trackers(session)
    return JSONResponse({
        "ok": True,
        "settings": {
            "source_url": await settings_service.get_setting(session, settings_service.TRACKER_SOURCE_URL),
            "parse_format": await settings_service.get_setting(session, settings_service.TRACKER_PARSE_FORMAT),
            "refresh_interval": await settings_service.get_setting(session, settings_service.TRACKER_REFRESH_INTERVAL),
            "valid_formats": list(tracker_service.VALID_FORMATS),
            "pool_count": len(effective),
            "source_count": len(sources),
            "effective_count": len(effective),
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


# --------------------------------------------------------------- Tracker 多来源
@router.get("/tracker-sources")
async def list_tracker_sources(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    await tracker_service.ensure_legacy_source(session)
    await session.commit()
    sources = await tracker_service.list_sources(session)
    effective = await tracker_service.get_effective_trackers(session)
    return JSONResponse({
        "ok": True,
        "count": len(sources),
        "effective_count": len(effective),
        "sources": [tracker_service.source_public(s, with_trackers=False) for s in sources],
    })


@router.post("/tracker-sources/import")
async def import_tracker_source(
    file: UploadFile = File(...),
    name: str = Form(""),
    parse_format: str = Form(""),
    enabled: bool = Form(True),
    session: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> JSONResponse:
    raw = await file.read()
    if not raw:
        raise ApiError("上传文件为空", status_code=400, field="file")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("utf-8", errors="ignore")
    fmt = (parse_format or "").strip()
    if fmt not in tracker_service.VALID_FORMATS:
        fname = (file.filename or "").lower()
        fmt = "json" if fname.endswith(".json") else "lines"
    src = TrackerSource(
        name=(name or file.filename or "导入来源").strip()[:128],
        source_type="file",
        content=text,
        parse_format=fmt,
        enabled=bool(enabled),
        trackers_json="[]",
    )
    session.add(src)
    await session.flush()
    result = await tracker_service.refresh_source(session, src)
    effective = await tracker_service.rebuild_effective(session)
    audit_service.add_log(session, admin, "tracker_source_import", "tracker_source", str(src.id), f"fmt={fmt} ok={result['ok']} count={result['count']}")
    await session.commit()
    return JSONResponse({
        "ok": True,
        "message": "导入完成",
        "source": tracker_service.source_public(src, with_trackers=True),
        "refresh": {"ok": result["ok"], "count": result["count"], "error": result["error"]},
        "effective_count": effective,
    })


@router.post("/tracker-sources")
async def create_tracker_source(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    source_type = str(payload.get("source_type") or "manual").strip()
    if source_type not in tracker_service.VALID_SOURCE_TYPES:
        raise ApiError(f"source_type 仅支持 {', '.join(tracker_service.VALID_SOURCE_TYPES)}", status_code=400, field="source_type")
    parse_format = str(payload.get("parse_format") or "lines").strip()
    if parse_format not in tracker_service.VALID_FORMATS:
        raise ApiError(f"parse_format 仅支持 {', '.join(tracker_service.VALID_FORMATS)}", status_code=400, field="parse_format")
    content = str(payload.get("content") or "").strip()
    if not content:
        raise ApiError("来源内容不能为空", status_code=400, field="content")
    name = str(payload.get("name") or "").strip() or "未命名来源"
    enabled = payload.get("enabled", True)
    src = TrackerSource(
        name=name[:128],
        source_type=source_type,
        content=content,
        parse_format=parse_format,
        enabled=bool(enabled),
        trackers_json="[]",
    )
    session.add(src)
    await session.flush()
    result = await tracker_service.refresh_source(session, src)
    effective = await tracker_service.rebuild_effective(session)
    audit_service.add_log(session, admin, "tracker_source_create", "tracker_source", str(src.id), f"type={source_type} fmt={parse_format} ok={result['ok']}")
    await session.commit()
    return JSONResponse({
        "ok": True,
        "message": "来源已新增" + ("" if result["ok"] else "（首次解析失败，可稍后单独刷新）"),
        "source": tracker_service.source_public(src, with_trackers=True),
        "refresh": {"ok": result["ok"], "count": result["count"], "error": result["error"]},
        "effective_count": effective,
    })


@router.put("/tracker-sources/{source_id}")
async def update_tracker_source(source_id: int, payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    src = await tracker_service.get_source(session, source_id)
    if src is None:
        raise NotFoundError("Tracker 来源不存在")
    content_changed = False
    if "name" in payload:
        src.name = str(payload["name"] or "").strip()[:128] or src.name
    if "source_type" in payload:
        st = str(payload["source_type"]).strip()
        if st not in tracker_service.VALID_SOURCE_TYPES:
            raise ApiError(f"source_type 仅支持 {', '.join(tracker_service.VALID_SOURCE_TYPES)}", status_code=400, field="source_type")
        if st != src.source_type:
            src.source_type = st
            content_changed = True
    if "content" in payload:
        c = str(payload["content"] or "").strip()
        if c != src.content:
            src.content = c
            content_changed = True
    if "parse_format" in payload:
        fmt = str(payload["parse_format"]).strip()
        if fmt not in tracker_service.VALID_FORMATS:
            raise ApiError(f"parse_format 仅支持 {', '.join(tracker_service.VALID_FORMATS)}", status_code=400, field="parse_format")
        if fmt != src.parse_format:
            src.parse_format = fmt
            content_changed = True
    if "enabled" in payload:
        src.enabled = bool(payload["enabled"])
    src.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await session.flush()
    if content_changed:
        await tracker_service.refresh_source(session, src)
    effective = await tracker_service.rebuild_effective(session)
    audit_service.add_log(session, admin, "tracker_source_update", "tracker_source", str(src.id), str(payload))
    await session.commit()
    return JSONResponse({
        "ok": True,
        "message": "来源已更新",
        "source": tracker_service.source_public(src, with_trackers=True),
        "effective_count": effective,
    })


@router.delete("/tracker-sources/{source_id}")
async def delete_tracker_source(source_id: int, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    src = await tracker_service.get_source(session, source_id)
    if src is None:
        raise NotFoundError("Tracker 来源不存在")
    await session.delete(src)
    await session.flush()
    effective = await tracker_service.rebuild_effective(session)
    audit_service.add_log(session, admin, "tracker_source_delete", "tracker_source", str(source_id), "")
    await session.commit()
    return JSONResponse({"ok": True, "message": "来源已删除", "effective_count": effective})


@router.post("/tracker-sources/{source_id}/refresh")
async def refresh_tracker_source(source_id: int, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    src = await tracker_service.get_source(session, source_id)
    if src is None:
        raise NotFoundError("Tracker 来源不存在")
    result = await tracker_service.refresh_source(session, src)
    effective = await tracker_service.rebuild_effective(session)
    audit_service.add_log(session, admin, "tracker_source_refresh", "tracker_source", str(source_id), f"ok={result['ok']} count={result['count']}")
    await session.commit()
    return JSONResponse({
        "ok": result["ok"],
        "result": result,
        "source": tracker_service.source_public(src, with_trackers=True),
        "effective_count": effective,
    })


@router.get("/trackers/effective")
async def list_effective_trackers(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    effective = await tracker_service.get_effective_trackers(session)
    return JSONResponse({"ok": True, "count": len(effective), "trackers": effective})


# --------------------------------------------------------------- 兼容旧接口
@router.post("/trackers/refresh")
async def manual_refresh(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    result = await tracker_service.refresh_all(session)
    audit_service.add_log(
        session, admin, "tracker_refresh", "tracker", "pool",
        f"sources={result['sources']} ok={result['ok_sources']} effective={result['effective']}",
    )
    await session.commit()
    return JSONResponse({"ok": result["ok"], "result": result})


@router.get("/trackers")
async def list_trackers(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    effective = await tracker_service.get_effective_trackers(session)
    return JSONResponse({
        "ok": True,
        "count": len(effective),
        "trackers": [{"url": u, "source": "effective"} for u in effective],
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


# --------------------------------------------------------------- DHT Bootstrap 节点
@router.get("/dht-bootstraps")
async def list_dht_bootstraps(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    rows = await dht_bootstrap_service.list_bootstraps(session)
    return JSONResponse({
        "ok": True,
        "count": len(rows),
        "bootstraps": [dht_bootstrap_service.public(r) for r in rows],
    })


@router.post("/dht-bootstraps")
async def create_dht_bootstrap(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    row = await dht_bootstrap_service.create_bootstrap(
        session,
        node=payload.get("node"),
        enabled=bool(payload.get("enabled", True)),
    )
    audit_service.add_log(session, admin, "dht_bootstrap_create", "dht_bootstrap", str(row.id), row.node)
    await session.commit()
    return JSONResponse({"ok": True, "message": "DHT Bootstrap 节点已新增", "bootstrap": dht_bootstrap_service.public(row)})


@router.patch("/dht-bootstraps/{bootstrap_id}")
async def update_dht_bootstrap(bootstrap_id: int, payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    row = await dht_bootstrap_service.get_bootstrap(session, bootstrap_id)
    if row is None:
        raise NotFoundError("DHT Bootstrap 节点不存在")
    await dht_bootstrap_service.update_bootstrap(session, row, payload)
    audit_service.add_log(session, admin, "dht_bootstrap_update", "dht_bootstrap", str(row.id), str(payload))
    await session.commit()
    return JSONResponse({"ok": True, "message": "DHT Bootstrap 节点已更新", "bootstrap": dht_bootstrap_service.public(row)})


@router.delete("/dht-bootstraps/{bootstrap_id}")
async def delete_dht_bootstrap(bootstrap_id: int, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    row = await dht_bootstrap_service.get_bootstrap(session, bootstrap_id)
    if row is None:
        raise NotFoundError("DHT Bootstrap 节点不存在")
    await dht_bootstrap_service.delete_bootstrap(session, row)
    audit_service.add_log(session, admin, "dht_bootstrap_delete", "dht_bootstrap", str(bootstrap_id), "")
    await session.commit()
    return JSONResponse({"ok": True, "message": "DHT Bootstrap 节点已删除"})
