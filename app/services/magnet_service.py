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
import threading
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set

import libtorrent as lt

from ..db import database
from ..models import MagnetTask
from . import dht_bootstrap_service, dht_service, settings_service, tracker_service

log = logging.getLogger("btinfo.magnet")

BASE_DIR = Path(__file__).resolve().parents[2]
TORRENTS_DIR = BASE_DIR / "torrents"
DOWNLOAD_DIR = BASE_DIR / "torrents" / "_downloads"
TORRENTS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

_session: Optional["lt.session"] = None
_background: Set[asyncio.Task] = set()

# ---------------------------------------------------------------------------
# 会话 / 句柄生命周期守卫（修复 bug d：invalid torrent handle used）
#
# 设计要点：
# 1) 一个 libtorrent 会话只要仍持有本服务创建的活跃 handle，就保留强引用，绝不在
#    使用期间被销毁；会话重建后旧会话在其 handle 全部释放前仍存活，新任务走新会话。
# 2) 每个任务只对自己「创建 handle 的那个会话对象」执行 remove_torrent，绝不碰他人
#    或已淘汰会话里的 handle；remove 前校验 handle.is_valid()。
# 3) add/remove 的计数与引用表由锁保护，多任务并发安全。
# 4) 每次使用 handle 前校验 is_valid()，失效即让本任务失败而非抛出底层 RuntimeError。
# ---------------------------------------------------------------------------
_lock = threading.RLock()
_alive_sessions: Dict[int, "lt.session"] = {}
_active_handle_counts: Dict[int, int] = {}

# 是否曾对会话应用过「非默认」网络选项：用于在开关全部关闭时把会话恢复默认一次。
_network_custom_state = False


def _register_handle(ses: "lt.session") -> None:
    with _lock:
        k = id(ses)
        _alive_sessions.setdefault(k, ses)
        _active_handle_counts[k] = _active_handle_counts.get(k, 0) + 1


def _unregister_handle(ses: "lt.session") -> None:
    with _lock:
        k = id(ses)
        n = _active_handle_counts.get(k, 0) - 1
        if n <= 0:
            _active_handle_counts.pop(k, None)
            # 已不是当前会话则释放强引用，让旧会话可被回收
            if _session is not ses:
                _alive_sessions.pop(k, None)
        else:
            _active_handle_counts[k] = n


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
    with _lock:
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
            _alive_sessions[id(ses)] = ses
            _active_handle_counts.setdefault(id(ses), 0)
        return _session


def reset_conversion_session() -> None:
    """丢弃当前会话引用；若其仍持有活跃 handle，则保留强引用直到句柄全部释放。"""
    global _session
    with _lock:
        old = _session
        _session = None
        if old is not None:
            k = id(old)
            if _active_handle_counts.get(k, 0) <= 0:
                _alive_sessions.pop(k, None)


def network_session_settings(net: Dict[str, object]) -> Dict[str, object]:
    """把「网络高级选项」映射为 libtorrent 会话设置。

    始终返回全部相关键，以便关闭开关时恢复到 libtorrent 默认（等同历史行为）：
    - force_tcp：关闭 uTP 出/入，仅走 TCP；
    - protocol_encryption：MSE/PE 协议加密，强制出站加密、入站允许、both 级别、优先 rc4。
    """
    force_tcp = bool(net.get("force_tcp"))
    encrypt = bool(net.get("protocol_encryption"))
    return {
        "enable_outgoing_utp": not force_tcp,
        "enable_outgoing_tcp": True,
        "enable_incoming_utp": not force_tcp,
        "out_enc_policy": int(lt.enc_policy.pe_forced if encrypt else lt.enc_policy.pe_enabled),
        "in_enc_policy": int(lt.enc_policy.pe_enabled),
        "allowed_enc_level": int(lt.enc_level.both),
        "prefer_rc4": encrypt,
    }


def apply_network_settings(ses: Optional["lt.session"], net: Dict[str, object]) -> None:
    """把网络高级选项应用到会话。全部关闭且从未改动过时跳过，保证默认行为不变。"""
    global _network_custom_state
    if ses is None:
        return
    custom = bool(net.get("force_tcp") or net.get("protocol_encryption"))
    if not custom and not _network_custom_state:
        return
    try:
        ses.apply_settings(network_session_settings(net))
        _network_custom_state = custom
    except Exception:  # noqa: BLE001
        pass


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


async def _read_network_settings() -> Dict[str, object]:
    """读取网络高级选项；失败时回落为「全部关闭」（与历史行为一致）。"""
    try:
        async with database.sessionmaker() as s:
            return await settings_service.get_magnet_network_settings(s)
    except Exception:  # noqa: BLE001
        return {
            "force_tcp": False,
            "protocol_encryption": False,
            "auto_retry": False,
            "retry_count": 2,
            "adaptive_timeout": False,
        }


async def _attempt_fetch(
    ses: "lt.session",
    magnet_uri: str,
    merged_trackers: List[str],
    timeout: int,
    adaptive: bool,
) -> tuple:
    """单次尝试拉取元数据并生成 .torrent 字节。

    handle 生命周期严格局限于本次尝试：注册 -> 使用（每次使用前校验 is_valid）
    -> finally 仅从「本尝试所使用的会话对象」移除此 handle。返回 (infohash, name, data)。
    """
    handle = None
    _register_handle(ses)
    try:
        params = lt.parse_magnet_uri(magnet_uri)
        params.save_path = str(DOWNLOAD_DIR)
        # 获取元数据阶段：把「站点生效 + 自定义」合并去重后的 tracker 加入 add_torrent_params.trackers
        if merged_trackers:
            existing = list(getattr(params, "trackers", []) or [])
            params.trackers = _dedupe_trackers(existing + merged_trackers)
        handle = ses.add_torrent(params)
        try:
            ses.start_dht()  # 显式确保 DHT 已启动
        except Exception:  # noqa: BLE001
            pass

        start = time.monotonic()
        base_timeout = max(1, timeout)
        deadline = start + base_timeout
        # 自适应超时：长时间 0 peer 提前失败；一旦出现 peer 则适度延长。
        zero_peer_grace = min(base_timeout, 30)
        extended_deadline = start + base_timeout * 1.5
        had_peer = False

        while True:
            if not handle.is_valid():
                raise RuntimeError("torrent handle 已失效（会话被重建或已移除）")
            st = handle.status()
            if st.has_metadata:
                break
            now = time.monotonic()
            if adaptive:
                peers = int(getattr(st, "num_peers", 0) or 0)
                if peers > 0:
                    had_peer = True
                    if deadline < extended_deadline:
                        deadline = extended_deadline
                elif not had_peer and (now - start) >= zero_peer_grace:
                    raise TimeoutError(f"长时间 0 peer 提前失败（{int(now - start)} 秒）")
            if now > deadline:
                if adaptive and had_peer:
                    raise TimeoutError(f"获取元数据超时（{timeout} 秒，已按自适应延长）")
                raise TimeoutError(f"获取元数据超时（{timeout} 秒）")
            await asyncio.sleep(0.4)

        if not handle.is_valid():
            raise RuntimeError("torrent handle 在取得元数据后失效")
        ti = handle.torrent_file()
        ct = lt.create_torrent(ti)
        data = lt.bencode(ct.generate())
        # 生效立即作用于所有任务：把「站点生效 + 自定义」tracker（去重）写入 announce / announce-list
        data = embed_trackers(data, merged_trackers)
        infohash = str(ti.info_hash())
        name = ti.name() or ""
        return infohash, name, data
    finally:
        if handle is not None:
            try:
                if handle.is_valid():
                    ses.remove_torrent(handle)
            except Exception:  # noqa: BLE001
                pass
        _unregister_handle(ses)


async def _apply_dht(ses: "lt.session") -> None:
    try:
        async with database.sessionmaker() as s:
            eff = await dht_service.get_effective(s)
        dht_service.apply_to_session(ses, eff)
    except Exception:  # noqa: BLE001
        pass


async def _apply_dht_bootstraps(ses: "lt.session") -> None:
    """把后台所有 enabled 的 DHT bootstrap 节点应用到会话。

    拼成逗号分隔的 ``dht_bootstrap_nodes`` 后 apply_settings 并 start_dht()；
    若没有任何启用节点，则不设置（沿用 libtorrent 内置默认）。
    """
    try:
        async with database.sessionmaker() as s:
            nodes = await dht_bootstrap_service.get_enabled_nodes(s)
    except Exception:  # noqa: BLE001
        return
    if not nodes:
        return
    try:
        ses.apply_settings({"dht_bootstrap_nodes": ",".join(nodes)})
        ses.start_dht()
    except Exception:  # noqa: BLE001
        pass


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

    # 网络高级选项（默认全部关闭 => 行为与历史完全一致）
    net = await _read_network_settings()

    ses = get_conversion_session()
    # 应用管理员保存的 DHT 配置
    await _apply_dht(ses)
    # 应用后台 DHT bootstrap 节点（为空则沿用内置默认）
    await _apply_dht_bootstraps(ses)
    # 应用 force_tcp / protocol_encryption（关闭时不改动会话）
    apply_network_settings(ses, net)

    auto_retry = bool(net.get("auto_retry"))
    try:
        retry_count = int(net.get("retry_count") or 0)
    except (TypeError, ValueError):
        retry_count = 0
    if retry_count < 0:
        retry_count = 0
    attempts = 1 + (retry_count if auto_retry else 0)
    adaptive = bool(net.get("adaptive_timeout"))

    last_message = "获取失败"
    for attempt in range(attempts):
        try:
            infohash, name, data = await _attempt_fetch(ses, magnet_uri, merged_trackers, timeout, adaptive)
            name = name or f"task_{task_id}"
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
            log.info("magnet task %s completed info_hash=%s name=%s (attempt %s/%s)",
                     task_id, infohash, name, attempt + 1, attempts)
            return
        except TimeoutError as exc:
            last_message = f"获取失败：{exc}"
        except Exception as exc:  # noqa: BLE001
            last_message = f"获取失败：{type(exc).__name__}: {exc}"

        if attempt < attempts - 1:
            log.warning("magnet task %s attempt %s/%s failed, will retry: %s",
                        task_id, attempt + 1, attempts, last_message)
            await asyncio.sleep(1.0)
            # 重试前：若会话在期间被重建，则重新取得当前会话并重新应用配置
            ses = get_conversion_session()
            await _apply_dht(ses)
            await _apply_dht_bootstraps(ses)
            apply_network_settings(ses, net)

    await _fail(task_id, last_message)


def spawn_conversion(task_id: int, custom_trackers: Optional[List[str]] = None) -> None:
    """在当前事件循环中启动后台转换任务。"""
    task = asyncio.create_task(run_conversion(task_id, custom_trackers))
    _background.add(task)
    task.add_done_callback(_background.discard)
