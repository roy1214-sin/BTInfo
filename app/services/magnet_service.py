"""磁力链 -> 种子文件 转换服务（真实 libtorrent）。

实现要点：
- 使用独立 libtorrent 会话，显式 start_dht()；
- add_torrent(parse_magnet_uri(uri)) 后轮询 handle.status().has_metadata；
- 拿到 torrent_info 后用 create_torrent(ti).generate() 生成 .torrent 并 bencode 落盘；
- 超时/失败：标记任务 failed、保留记录（提交时已扣条目配额），不自动删除。
"""

from __future__ import annotations

import asyncio
import logging
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Set

import libtorrent as lt

from ..db import database
from ..models import MagnetTask
from . import dht_service, settings_service, tracker_service

log = logging.getLogger("btinfo.magnet")

BASE_DIR = Path(__file__).resolve().parents[2]
TORRENTS_DIR = BASE_DIR / "torrents"
DOWNLOAD_DIR = BASE_DIR / "torrents" / "_downloads"
TORRENTS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

_session: Optional["lt.session"] = None
_background: Set[asyncio.Task] = set()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dedupe_trackers(items) -> List[str]:
    """去重并过滤，仅保留 http/https/udp 开头的 tracker。"""
    out: List[str] = []
    seen: set = set()
    for it in items or []:
        u = str(it or "").strip()
        if not u:
            continue
        if not u.lower().startswith(("http://", "https://", "udp://")):
            continue
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def peek_conversion_session() -> Optional["lt.session"]:
    return _session


def get_conversion_session() -> "lt.session":
    """取得（惰性创建）转换用 libtorrent 会话，显式启动 DHT 等子系统。"""
    global _session
    if _session is None:
        ses = lt.session()
        ses.apply_settings(
            {
                "listen_interfaces": "0.0.0.0:6891",
                "enable_dht": True,
                "enable_lsd": True,
            }
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            ses.start_dht()
            ses.start_upnp()
            ses.start_natpmp()
            ses.start_lsd()
        dht_service.apply_to_session(ses, dht_service.FIELD_DEFAULTS)
        _session = ses
    return _session


def reset_conversion_session() -> None:
    global _session
    _session = None


async def _set_status(task_id: int, **fields) -> None:
    if database.sessionmaker is None:
        return
    async with database.sessionmaker() as s:
        task = await s.get(MagnetTask, task_id)
        if task is None:
            return
        for k, v in fields.items():
            setattr(task, k, v)
        task.updated_at = _now()
        await s.commit()


async def _fail(task_id: int, message: str) -> None:
    await _set_status(task_id, status="failed", error_message=message)
    log.warning("magnet task %s failed: %s", task_id, message)


def embed_trackers(data: bytes, effective: List[str]) -> bytes:
    """把生效 tracker（去重）写入 .torrent 的 announce / announce-list。

    生效集合为空时原样返回。这样磁力链转换生成的种子立即带上当前启用来源的 tracker。
    """
    uniq = [u for i, u in enumerate(effective) if u and u not in effective[:i]]
    if not uniq:
        return data
    dec = lt.bdecode(data)
    dec.pop(b"announce", None)
    dec.pop(b"announce-list", None)
    dec[b"announce"] = uniq[0].encode("utf-8")
    if len(uniq) > 1:
        dec[b"announce-list"] = [[u.encode("utf-8")] for u in uniq]
    return lt.bencode(dec)


async def run_conversion(task_id: int, custom_trackers: Optional[List[str]] = None) -> None:
    if database.sessionmaker is None:
        return
    async with database.sessionmaker() as s:
        task = await s.get(MagnetTask, task_id)
        if task is None or task.status in ("completed", "failed"):
            return
        magnet_uri = task.magnet_uri
        timeout = int(task.timeout_seconds or 120)
        task.status = "fetching"
        task.updated_at = _now()
        await s.commit()

    custom_trackers = _dedupe_trackers(custom_trackers)

    # 读取站点生效 trackers（获取元数据 + 生成 .torrent 时与自定义 tracker 合并去重）
    try:
        async with database.sessionmaker() as s:
            site_effective = await tracker_service.get_effective_trackers(s)
    except Exception:  # noqa: BLE001
        site_effective = []
    site_effective = _dedupe_trackers(site_effective)
    merged_trackers = _dedupe_trackers(list(site_effective) + list(custom_trackers))

    ses = get_conversion_session()
    # 应用管理员保存的 DHT 配置
    try:
        async with database.sessionmaker() as s:
            eff = await dht_service.get_effective(s)
        dht_service.apply_to_session(ses, eff)
    except Exception:  # noqa: BLE001
        pass

    handle = None
    try:
        params = lt.parse_magnet_uri(magnet_uri)
        params.save_path = str(DOWNLOAD_DIR)
        # 获取元数据阶段：把「站点生效 + 自定义」合并去重后的 tracker 加入 add_torrent_params.trackers
        if merged_trackers:
            existing = list(getattr(params, "trackers", []) or [])
            params.trackers = _dedupe_trackers(existing + merged_trackers)
        handle = ses.add_torrent(params)
        ses.start_dht()  # 显式确保 DHT 已启动

        deadline = time.monotonic() + max(1, timeout)
        while True:
            st = handle.status()
            if st.has_metadata:
                break
            if time.monotonic() > deadline:
                raise TimeoutError(f"获取元数据超时（{timeout} 秒）")
            await asyncio.sleep(0.4)

        ti = handle.torrent_file()
        ct = lt.create_torrent(ti)
        data = lt.bencode(ct.generate())

        # 生效立即作用于所有任务：把「站点生效 + 自定义」tracker（去重）写入 announce / announce-list
        data = embed_trackers(data, merged_trackers)

        infohash = str(ti.info_hash())
        name = ti.name() or f"task_{task_id}"
        path = TORRENTS_DIR / f"{task_id}_{infohash}.torrent"
        path.write_bytes(data)
        # 自检：生成的 .torrent 能被 torrent_info 正常加载
        lt.torrent_info(str(path))

        await _set_status(
            task_id,
            status="completed",
            info_hash=infohash,
            label=name,
            file_name=name,
            torrent_path=str(path),
            error_message=None,
            completed_at=_now(),
        )
        log.info("magnet task %s completed info_hash=%s name=%s", task_id, infohash, name)
    except TimeoutError as exc:
        await _fail(task_id, f"获取失败：{exc}")
    except Exception as exc:  # noqa: BLE001
        await _fail(task_id, f"获取失败：{type(exc).__name__}: {exc}")
    finally:
        if handle is not None:
            try:
                ses.remove_torrent(handle)
            except Exception:  # noqa: BLE001
                pass


def spawn_conversion(task_id: int, custom_trackers: Optional[List[str]] = None) -> None:
    """在当前事件循环中启动后台转换任务。"""
    task = asyncio.create_task(run_conversion(task_id, custom_trackers))
    _background.add(task)
    task.add_done_callback(_background.discard)
