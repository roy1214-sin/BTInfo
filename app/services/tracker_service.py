"""Tracker 刷新服务：多来源管理、格式解析、合并去重、生效集合维护、定时刷新。

生效集合约定：每条 TrackerSource 解析出的 tracker 列表存入 ``trackers_json``；
所有 **启用** 来源的列表并集（去重后）重建到 ``tracker_pool`` 作为「生效集合」，
磁力链转换时读取该集合写入 announce / announce-list。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import TrackerPool, TrackerSource
from . import settings_service

log = logging.getLogger("btinfo.tracker")

VALID_FORMATS = ("lines", "comma", "json")
VALID_SOURCE_TYPES = ("url", "manual", "file")
_scheduler = None

# 内置默认公共 trackers（开箱即用，幂等种入，按 url 去重）
BUILTIN_TRACKERS: List[str] = [
    "udp://tracker.opentrackr.org:1337/announce",
    "udp://open.demonii.com:1337/announce",
    "udp://tracker.openbittorrent.com:6969/announce",
    "udp://exodus.desync.com:6969/announce",
    "udp://tracker.torrent.eu.org:451/announce",
    "https://tracker.tamersunion.org:443/announce",
    "udp://open.stealth.si:80/announce",
    "udp://tracker.dler.org:6969/announce",
]
BUILTIN_TRACKER_SOURCE_NAME = "内置公共 Tracker"


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dedupe(items: List[str]) -> List[str]:
    seen: set = set()
    out: List[str] = []
    for it in items:
        u = (it or "").strip()
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def parse_trackers(text: str, fmt: str) -> List[str]:
    if fmt == "lines":
        return [line.strip() for line in text.splitlines() if line.strip()]
    if fmt == "comma":
        return [p.strip() for p in text.split(",") if p.strip()]
    if fmt == "json":
        data = json.loads(text)
        if not isinstance(data, list):
            raise ValueError("JSON 需为数组")
        return [str(x).strip() for x in data if str(x).strip()]
    raise ValueError(f"未知的解析格式：{fmt}")


async def fetch_url(url: str, timeout: float = 10.0) -> str:
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.text


# --------------------------------------------------------------- 来源公共视图
def source_public(s: TrackerSource, with_trackers: bool = False) -> Dict[str, Any]:
    try:
        trackers = json.loads(s.trackers_json or "[]")
        if not isinstance(trackers, list):
            trackers = []
    except (ValueError, TypeError):
        trackers = []
    out = {
        "id": s.id,
        "name": s.name,
        "source_type": s.source_type,
        "content": s.content,
        "parse_format": s.parse_format,
        "enabled": bool(s.enabled),
        "builtin": s.source_type == "builtin",
        "tracker_count": len(trackers),
        "last_refresh_at": s.last_refresh_at.isoformat() if s.last_refresh_at else None,
        "last_refresh_status": s.last_refresh_status,
        "last_refresh_message": s.last_refresh_message,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }
    if with_trackers:
        out["trackers"] = trackers
    return out


async def list_sources(session: AsyncSession) -> List[TrackerSource]:
    return list((await session.execute(select(TrackerSource).order_by(TrackerSource.id))).scalars().all())


async def get_source(session: AsyncSession, source_id: int) -> Optional[TrackerSource]:
    return await session.get(TrackerSource, source_id)


async def ensure_legacy_source(session: AsyncSession) -> None:
    """兼容旧版单一 source_url 配置：若尚无任何来源且旧设置存在，则迁移为一条 URL 来源。"""
    existing = (await session.execute(select(TrackerSource.id).limit(1))).scalars().first()
    if existing is not None:
        return
    url = await settings_service.get_setting(session, settings_service.TRACKER_SOURCE_URL) or ""
    fmt = await settings_service.get_setting(session, settings_service.TRACKER_PARSE_FORMAT) or "lines"
    if not str(url).strip():
        return
    src = TrackerSource(
        name="默认来源",
        source_type="url",
        content=str(url).strip(),
        parse_format=fmt if fmt in VALID_FORMATS else "lines",
        enabled=True,
        trackers_json="[]",
    )
    session.add(src)
    await session.flush()


async def ensure_builtin_trackers(session: AsyncSession) -> int:
    """幂等种入内置公共 tracker：作为一条 source_type='builtin' 的来源。

    按 url 去重：已在任何来源中出现的 tracker 不再重复加入；来源/条目已存在则跳过。
    种入后重建生效集合，保证内置 tracker 立刻可见、启用。返回本次新增的 tracker 数。
    """
    sources = await list_sources(session)
    existing_urls: set = set()
    builtin: Optional[TrackerSource] = None
    for s in sources:
        if s.source_type == "builtin":
            builtin = s
        try:
            lst = json.loads(s.trackers_json or "[]")
        except (ValueError, TypeError):
            lst = []
        if not isinstance(lst, list):
            lst = []
        for u in lst:
            u = str(u).strip()
            if u:
                existing_urls.add(u)

    if builtin is None:
        builtin = TrackerSource(
            name=BUILTIN_TRACKER_SOURCE_NAME,
            source_type="builtin",
            content="",
            parse_format="lines",
            enabled=True,
            trackers_json="[]",
        )
        session.add(builtin)
        await session.flush()
        builtin_list: List[str] = []
    else:
        try:
            builtin_list = json.loads(builtin.trackers_json or "[]")
        except (ValueError, TypeError):
            builtin_list = []
        if not isinstance(builtin_list, list):
            builtin_list = []
        builtin_list = [str(u).strip() for u in builtin_list if str(u).strip()]

    added = [u for u in BUILTIN_TRACKERS if u not in existing_urls]
    if added:
        builtin_list.extend(added)
        builtin.trackers_json = json.dumps(builtin_list, ensure_ascii=False)
        builtin.content = "\n".join(builtin_list)
        builtin.updated_at = _now()
        await session.flush()
    await rebuild_effective(session)
    return len(added)


# --------------------------------------------------------------- 解析 / 刷新
async def parse_source(source: TrackerSource) -> List[str]:
    """根据来源类型解析出 tracker 列表（不写库）。URL 来源会实时拉取。"""
    fmt = source.parse_format or "lines"
    if fmt not in VALID_FORMATS:
        fmt = "lines"
    if source.source_type == "url":
        url = (source.content or "").strip()
        if not url:
            raise ValueError("URL 来源缺少 URL")
        text = await fetch_url(url)
    else:
        text = source.content or ""
    if not text.strip():
        raise ValueError("来源内容为空")
    return _dedupe(parse_trackers(text, fmt))


async def refresh_source(session: AsyncSession, source: TrackerSource) -> Dict[str, Any]:
    """刷新单条来源：解析并写入 trackers_json 与最近刷新状态。失败保留旧结果。"""
    try:
        parsed = await parse_source(source)
        if not parsed:
            raise ValueError("解析结果为空")
        source.trackers_json = json.dumps(parsed, ensure_ascii=False)
        source.last_refresh_at = _now()
        source.last_refresh_status = "ok"
        source.last_refresh_message = None
        source.updated_at = _now()
        await session.flush()
        log.info("tracker source %s refresh ok count=%s", source.id, len(parsed))
        return {"ok": True, "count": len(parsed), "trackers": parsed, "error": None}
    except Exception as exc:  # noqa: BLE001
        source.last_refresh_at = _now()
        source.last_refresh_status = "failed"
        source.last_refresh_message = f"{type(exc).__name__}: {exc}"
        source.updated_at = _now()
        await session.flush()
        log.warning("tracker source %s refresh failed: %s", source.id, exc)
        return {"ok": False, "count": 0, "trackers": [], "error": source.last_refresh_message}


# --------------------------------------------------------------- 生效集合
async def rebuild_effective(session: AsyncSession) -> int:
    """重算生效集合：所有启用来源并集去重，重建 tracker_pool。返回生效数量。"""
    sources = await list_sources(session)
    merged: List[str] = []
    seen: set = set()
    for s in sources:
        if not s.enabled:
            continue
        try:
            trackers = json.loads(s.trackers_json or "[]")
        except (ValueError, TypeError):
            trackers = []
        if not isinstance(trackers, list):
            trackers = []
        for u in trackers:
            u = str(u).strip()
            if u and u not in seen:
                seen.add(u)
                merged.append(u)
    await session.execute(delete(TrackerPool))
    for u in merged:
        session.add(TrackerPool(url=u, source="effective"))
    await session.flush()
    return len(merged)


async def get_effective_trackers(session: AsyncSession) -> List[str]:
    rows = (await session.execute(select(TrackerPool.url).order_by(TrackerPool.id))).scalars().all()
    return [u for u in rows if u]


async def list_pool(session: AsyncSession) -> List[TrackerPool]:
    return list((await session.execute(select(TrackerPool).order_by(TrackerPool.id))).scalars().all())


async def refresh_all(session: AsyncSession) -> Dict[str, Any]:
    """刷新所有来源并重建生效集合。"""
    sources = await list_sources(session)
    if not sources:
        await ensure_legacy_source(session)
        sources = await list_sources(session)
    results = []
    for s in sources:
        r = await refresh_source(session, s)
        results.append({"id": s.id, "name": s.name, "ok": r["ok"], "count": r["count"], "error": r["error"]})
    effective = await rebuild_effective(session)
    await session.commit()
    ok_count = sum(1 for r in results if r["ok"])
    return {
        "ok": ok_count == len(results) if results else False,
        "sources": len(results),
        "ok_sources": ok_count,
        "effective": effective,
        "results": results,
    }


# --------------------------------------------------------------- 定时刷新
async def scheduled_refresh() -> None:
    from ..db import database

    if database.sessionmaker is None:
        return
    async with database.sessionmaker() as s:
        await refresh_all(s)


def start_scheduler(interval_seconds: int) -> None:
    global _scheduler
    if _scheduler is not None:
        return
    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(
        scheduled_refresh,
        "interval",
        seconds=max(60, int(interval_seconds or 86400)),
        id="tracker_refresh",
        replace_existing=True,
    )
    _scheduler.start()
    log.info("tracker refresh scheduler started, interval=%ss", max(60, int(interval_seconds or 86400)))


def reschedule(interval_seconds: int) -> None:
    global _scheduler
    secs = max(60, int(interval_seconds or 86400))
    if _scheduler is None:
        start_scheduler(secs)
        return
    try:
        _scheduler.reschedule_job("tracker_refresh", trigger="interval", seconds=secs)
    except Exception:  # noqa: BLE001
        pass


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        try:
            _scheduler.shutdown(wait=False)
        except Exception:  # noqa: BLE001
            pass
        _scheduler = None
