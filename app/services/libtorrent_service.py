"""libtorrent 会话初始化。

要求：初始化时逐项调用 start_dht()/start_upnp()/start_natpmp()/start_lsd()，
并设置 listen_interfaces 至少包含 0.0.0.0:6881。
"""

from __future__ import annotations

import threading
import warnings
from typing import Optional

import libtorrent as lt

DEFAULT_LISTEN_INTERFACES = "0.0.0.0:6881"
DEFAULT_CONNECTIONS_LIMIT = 100

_lock = threading.Lock()
_session: Optional[lt.session] = None


def build_session(
    connections_limit: int = DEFAULT_CONNECTIONS_LIMIT,
    listen_interfaces: str = DEFAULT_LISTEN_INTERFACES,
) -> "lt.session":
    """创建一个已启动各子系统的 libtorrent 会话。"""
    listen_interfaces = listen_interfaces or DEFAULT_LISTEN_INTERFACES
    if "0.0.0.0:6881" not in listen_interfaces:
        # 至少保证包含默认监听地址
        listen_interfaces = DEFAULT_LISTEN_INTERFACES + "," + listen_interfaces

    ses = lt.session()
    ses.apply_settings(
        {
            "listen_interfaces": listen_interfaces,
            "connections_limit": int(connections_limit),
            "enable_dht": True,
            "enable_lsd": True,
            "enable_upnp": True,
            "enable_natpmp": True,
        }
    )

    # 逐项启动，缺一不可
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        ses.start_dht()
        ses.start_upnp()
        ses.start_natpmp()
        ses.start_lsd()
    return ses


def init_global_session(
    connections_limit: int = DEFAULT_CONNECTIONS_LIMIT,
    listen_interfaces: str = DEFAULT_LISTEN_INTERFACES,
) -> "lt.session":
    """初始化并缓存全局会话。"""
    global _session
    with _lock:
        if _session is None:
            _session = build_session(connections_limit, listen_interfaces)
        return _session


def get_session() -> Optional["lt.session"]:
    return _session


def session_status() -> dict:
    """返回会话状态摘要（供状态接口使用）。"""
    ses = _session
    if ses is None:
        return {"running": False}
    settings = ses.get_settings()
    return {
        "running": True,
        "dht_running": bool(ses.is_dht_running()),
        "listen_interfaces": settings.get("listen_interfaces"),
        "connections_limit": settings.get("connections_limit"),
    }


def reset_global_session() -> None:
    """仅用于测试隔离。"""
    global _session
    with _lock:
        _session = None
