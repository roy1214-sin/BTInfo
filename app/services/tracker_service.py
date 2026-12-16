"""Tracker 刷新服务：格式解析、合并去重、失败保留旧列表、定时刷新。"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import TrackerPool
from . import settings_service

log = logging.getLogger("btinfo.tracker")

VALID_FORMATS = ("lines", "comma", "json")
_scheduler = None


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


async def list_pool(session: AsyncSession) -> List[TrackerPool]:
    return list((await session.execute(select(TrackerPool).order_by(TrackerPool.id))).scalars().all())


async def refresh(session: AsyncSession, source_url: str, fmt: str) -> Dict[str, Any]:
    """拉取并合并 tracker；任何失败均保留旧列表，不覆盖。"""
    existing = await list_pool(session)
    before = len(existing)
    existing_urls = {t.url for t in existing}
    try:
        if not source_url:
            raise ValueError("未配置 tracker 来源 URL")
        if fmt not in VALID_FORMATS:
            raise ValueError(f"未知的解析格式：{fmt}")
        text = await fetch_url(source_url)
        parsed = parse_trackers(text, fmt)
        if not parsed:
            raise ValueError("解析结果为空")
    except Exception as exc:  # noqa: BLE001
        log.warning("tracker refresh failed, keep old list (before=%s): %s", before, exc)
        return {
            "ok": False,
            "before": before,
            "after": before,
            "added": 0,
            "parsed": 0,
            "error": f"{type(exc).__name__}: {exc}",
        }

    added = 0
    for url in parsed:
        if url not in existing_urls:
            session.add(TrackerPool(url=url, source=source_url))
            existing_urls.add(url)
            added += 1
    await session.commit()
    after = before + added
    log.info("tracker refresh ok added=%s before=%s after=%s", added, before, after)
    return {"ok": True, "before": before, "after": after, "added": added, "parsed": len(parsed), "error": None}


async def scheduled_refresh() -> None:
    from ..db import database

    if database.sessionmaker is None:
        return
    async with database.sessionmaker() as s:
        url = await settings_service.get_setting(s, settings_service.TRACKER_SOURCE_URL) or ""
        fmt = await settings_service.get_setting(s, settings_service.TRACKER_PARSE_FORMAT) or "lines"
        await refresh(s, url, fmt)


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
