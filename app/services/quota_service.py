"""配额解析与校验服务。

解析顺序（用户级优先，组级兜底）：用户级配额(非空即生效，0 表示显式禁用) →
用户组配额(用户级为空时) → 均为空时为 0（不可用）。管理员同样遵循此规则。

新增类动作在配额为 0 或已超限时统一拒绝，文案固定为「剩余配额不足」，不暴露具体类型。
删除类动作不受配额约束。
"""

from __future__ import annotations

import os
from typing import Any, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import QuotaError
from ..models import Record, Torrent, User, UserGroup

# 新增动作类别 -> 对应配额字段
CATEGORY_FIELD = {
    "torrent": "storage_limit",
    "magnet": "magnet_limit",
    "comment_view": "comment_view_limit",
    "download": "download_limit",
    "download_traffic": "download_traffic_limit",
}

# 各类别计量方式：count 按条数，sum 按字节求和
_FIELD_MEASURE = {
    "storage_limit": ("sum", "torrent"),
    "magnet_limit": ("count", "magnet"),
    "comment_view_limit": ("count", "comment_view"),
    "download_limit": ("count", "download"),
    "download_traffic_limit": ("sum", "download"),
}


def resolve_quota_value(user: Any, group: Optional[Any], field: str) -> int:
    """纯函数：解析某配额字段的生效值。

    - 用户级非 None：直接生效（含 0，表示显式禁用）。
    - 用户级为 None：回落用户组（非 None 即生效，含 0）。
    - 均为 None：返回 0。
    """
    uv = getattr(user, field, None)
    if uv is not None:
        return int(uv)
    gv = getattr(group, field, None) if group is not None else None
    if gv is not None:
        return int(gv)
    return 0


def resolve_comment_policy(user: Any, group: Optional[Any], default: str = "on_success") -> Tuple[str, str]:
    """评论查看扣次策略：用户级优先，其次用户组，最后全局默认。

    返回 (policy, source)。
    """
    uv = getattr(user, "comment_view_policy", None)
    if uv:
        return uv, "user"
    gv = getattr(group, "comment_view_policy", None) if group is not None else None
    if gv:
        return gv, "group"
    return default, "default"


async def compute_usage(session: AsyncSession, user_id: int, field: str) -> int:
    # 存储空间 = 磁盘上该用户所有 .torrent 文件的实际字节数之和（KB 级），
    # 而非种子内容大小；这样历史上误记的 Record.size_bytes 也能被自动纠正。
    if field == "storage_limit":
        rows = (
            await session.execute(
                select(Torrent.torrent_path).where(Torrent.user_id == user_id)
            )
        ).scalars().all()
        total = 0
        for path in rows:
            if not path:
                continue
            try:
                total += os.path.getsize(path)
            except OSError:
                continue
        return int(total)
    measure, rtype = _FIELD_MEASURE[field]
    if measure == "sum":
        stmt = select(func.coalesce(func.sum(Record.size_bytes), 0)).where(
            Record.user_id == user_id, Record.record_type == rtype
        )
        val = (await session.execute(stmt)).scalar_one()
        return int(val or 0)
    stmt = select(func.count(Record.id)).where(
        Record.user_id == user_id, Record.record_type == rtype
    )
    val = (await session.execute(stmt)).scalar_one()
    return int(val or 0)


async def get_group_for_user(session: AsyncSession, user: User) -> Optional[UserGroup]:
    if user.group_id is None:
        return None
    return await session.get(UserGroup, user.group_id)


async def enforce_create(
    session: AsyncSession,
    user: User,
    group: Optional[UserGroup],
    category: str,
    amount: int = 0,
) -> Tuple[int, int]:
    """校验新增动作配额。通过返回 (limit, used)，不通过抛 QuotaError。"""
    field = CATEGORY_FIELD[category]
    limit = resolve_quota_value(user, group, field)
    if limit <= 0:
        raise QuotaError()
    used = await compute_usage(session, user.id, field)
    if used + amount > limit:
        raise QuotaError()
    return limit, used


async def quota_snapshot(session: AsyncSession, user: User, group: Optional[UserGroup]) -> dict:
    """返回用户各项配额的解析结果与已用量（用于展示）。"""
    out = {}
    for field in (
        "storage_limit",
        "magnet_limit",
        "comment_view_limit",
        "download_limit",
        "download_traffic_limit",
    ):
        limit = resolve_quota_value(user, group, field)
        used = await compute_usage(session, user.id, field)
        out[field] = {"limit": limit, "used": used}
    policy, _src = resolve_comment_policy(user, group)
    out["comment_view_policy"] = policy
    return out
