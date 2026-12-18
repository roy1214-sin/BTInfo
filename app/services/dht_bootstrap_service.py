"""DHT bootstrap 节点管理：内置默认节点幂等种入、CRUD、会话应用取值。

与 tracker 多来源类似：节点可增删改启停；内置节点（builtin=True）不可删除，仅可停用。
magnet_service 在磁力链转换时取所有 enabled 节点，拼成逗号分隔的 ``dht_bootstrap_nodes``
应用到转换会话；若没有任何启用节点则不设置（沿用 libtorrent 内置默认）。
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import ApiError, ConflictError
from ..models import DhtBootstrap

# 内置公共 DHT bootstrap 节点（开箱即用，幂等种入，按 node 去重）
BUILTIN_NODES: List[str] = [
    "router.bittorrent.com:6881",
    "dht.transmissionbt.com:6881",
    "router.utorrent.com:6881",
    "dht.libtorrent.org:25401",
    "dht.aelitis.com:6881",
    "router.bitcomet.com:6881",
    "dht.reniced.net:6881",
]

# host 不含空白与冒号，port 为 1-5 位数字
_NODE_RE = re.compile(r"^([^\s:/]+):(\d{1,5})$")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_node(node: Any) -> str:
    """校验并规范化 ``host:port``，非法抛 ApiError(400)。"""
    text = str(node or "").strip()
    m = _NODE_RE.match(text)
    if not m:
        raise ApiError("节点格式应为 host:port（如 router.bittorrent.com:6881）", status_code=400, field="node")
    port = int(m.group(2))
    if port < 1 or port > 65535:
        raise ApiError("端口需在 1-65535 之间", status_code=400, field="node")
    return f"{m.group(1)}:{port}"


def public(row: DhtBootstrap) -> Dict[str, Any]:
    return {
        "id": row.id,
        "node": row.node,
        "source": row.source,
        "enabled": bool(row.enabled),
        "builtin": bool(row.builtin),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def list_bootstraps(session: AsyncSession) -> List[DhtBootstrap]:
    return list((await session.execute(select(DhtBootstrap).order_by(DhtBootstrap.id))).scalars().all())


async def get_bootstrap(session: AsyncSession, bootstrap_id: int) -> Optional[DhtBootstrap]:
    return await session.get(DhtBootstrap, bootstrap_id)


async def _find_by_node(session: AsyncSession, node: str) -> Optional[DhtBootstrap]:
    return (await session.execute(select(DhtBootstrap).where(DhtBootstrap.node == node))).scalars().first()


async def ensure_builtin_bootstraps(session: AsyncSession) -> int:
    """幂等种入内置默认节点：按 node 去重，缺失才补入。返回新增数量。"""
    existing = {(row.node or "").strip() for row in await list_bootstraps(session)}
    added = 0
    for node in BUILTIN_NODES:
        if node in existing:
            continue
        session.add(DhtBootstrap(node=node, source="builtin", enabled=True, builtin=True))
        existing.add(node)
        added += 1
    if added:
        await session.flush()
    return added


async def create_bootstrap(
    session: AsyncSession, node: Any, enabled: bool = True, source: str = "manual"
) -> DhtBootstrap:
    node = normalize_node(node)
    if await _find_by_node(session, node) is not None:
        raise ConflictError(f"节点 {node} 已存在")
    row = DhtBootstrap(node=node, source=source, enabled=bool(enabled), builtin=False)
    session.add(row)
    await session.flush()
    return row


async def update_bootstrap(session: AsyncSession, row: DhtBootstrap, data: Dict[str, Any]) -> DhtBootstrap:
    if data.get("node") is not None:
        node = normalize_node(data["node"])
        if node != row.node:
            dup = await _find_by_node(session, node)
            if dup is not None and dup.id != row.id:
                raise ConflictError(f"节点 {node} 已存在")
            row.node = node
    if data.get("enabled") is not None:
        row.enabled = bool(data["enabled"])
    await session.flush()
    return row


async def delete_bootstrap(session: AsyncSession, row: DhtBootstrap) -> None:
    if row.builtin:
        raise ApiError("内置 DHT Bootstrap 节点不可删除，仅可停用", status_code=400, field="builtin")
    await session.delete(row)
    await session.flush()


async def get_enabled_nodes(session: AsyncSession) -> List[str]:
    rows = (
        await session.execute(
            select(DhtBootstrap.node).where(DhtBootstrap.enabled == True).order_by(DhtBootstrap.id)  # noqa: E712
        )
    ).scalars().all()
    return [n for n in rows if n]


async def build_dht_bootstrap_nodes(session: AsyncSession) -> str:
    """返回逗号分隔的 enabled 节点串；无启用节点时返回空串（调用方据此不设置）。"""
    return ",".join(await get_enabled_nodes(session))
