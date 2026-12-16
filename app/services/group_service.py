"""用户组服务：内置组种子、增删改、删除非内置组时的成员迁移。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import ForbiddenError, NotFoundError
from ..models import User, UserGroup

NORMAL_GROUP_NAME = "普通用户组"
ADMIN_GROUP_NAME = "管理员组"

QUOTA_FIELDS = (
    "storage_limit",
    "magnet_limit",
    "comment_view_limit",
    "download_limit",
    "download_traffic_limit",
)


def _quota_kwargs(quota: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not quota:
        return {}
    return {f: quota.get(f) for f in QUOTA_FIELDS if f in quota}


async def get_normal_group(session: AsyncSession) -> Optional[UserGroup]:
    return (
        await session.execute(select(UserGroup).where(UserGroup.group_type == "normal"))
    ).scalars().first()


async def get_admin_group(session: AsyncSession) -> Optional[UserGroup]:
    return (
        await session.execute(select(UserGroup).where(UserGroup.group_type == "admin"))
    ).scalars().first()


async def ensure_builtin_groups(
    session: AsyncSession,
    normal_quota: Optional[Dict[str, Any]] = None,
    admin_quota: Optional[Dict[str, Any]] = None,
) -> Dict[str, int]:
    """确保内置普通用户组/管理员组存在（幂等）。返回 {'normal': id, 'admin': id}。"""
    normal = await get_normal_group(session)
    if normal is None:
        normal = UserGroup(
            name=NORMAL_GROUP_NAME,
            is_builtin=True,
            group_type="normal",
            **_quota_kwargs(normal_quota),
        )
        session.add(normal)
        await session.flush()
    elif normal_quota:
        for f, v in _quota_kwargs(normal_quota).items():
            setattr(normal, f, v)

    admin = await get_admin_group(session)
    if admin is None:
        admin = UserGroup(
            name=ADMIN_GROUP_NAME,
            is_builtin=True,
            group_type="admin",
            **_quota_kwargs(admin_quota),
        )
        session.add(admin)
        await session.flush()
    elif admin_quota:
        for f, v in _quota_kwargs(admin_quota).items():
            setattr(admin, f, v)

    return {"normal": normal.id, "admin": admin.id}


async def list_groups(session: AsyncSession) -> List[UserGroup]:
    return list((await session.execute(select(UserGroup).order_by(UserGroup.id))).scalars().all())


async def create_group(session: AsyncSession, name: str, quota: Optional[Dict[str, Any]] = None) -> UserGroup:
    name = (name or "").strip()
    if not name:
        from ..errors import ApiError

        raise ApiError("用户组名称不能为空", status_code=400, field="name")
    exists = (
        await session.execute(select(UserGroup).where(UserGroup.name == name))
    ).scalars().first()
    if exists:
        from ..errors import ConflictError

        raise ConflictError("同名用户组已存在")
    group = UserGroup(name=name, is_builtin=False, group_type="normal", **_quota_kwargs(quota))
    session.add(group)
    await session.flush()
    return group


async def update_group(session: AsyncSession, group: UserGroup, data: Dict[str, Any]) -> UserGroup:
    if "name" in data and data["name"]:
        group.name = str(data["name"]).strip()
    for f in QUOTA_FIELDS:
        if f in data:
            group.__setattr__(f, data[f])
    if "comment_view_policy" in data:
        group.comment_view_policy = data["comment_view_policy"]
    await session.flush()
    return group


async def get_group(session: AsyncSession, group_id: int) -> UserGroup:
    group = await session.get(UserGroup, group_id)
    if group is None:
        raise NotFoundError("用户组不存在")
    return group


async def delete_group(session: AsyncSession, group_id: int) -> Dict[str, Any]:
    """删除非内置用户组：先迁移组内用户到普通用户组，再删除用户组。

    内置组（普通用户组/管理员组）禁止删除。
    """
    group = await get_group(session, group_id)
    if group.is_builtin:
        raise ForbiddenError("内置用户组不可删除")

    normal = await get_normal_group(session)
    if normal is None:
        raise NotFoundError("内置普通用户组缺失，无法迁移成员")

    # 1) 先把组内用户的 group_id 更新为普通用户组
    await session.execute(
        update(User).where(User.group_id == group.id).values(group_id=normal.id)
    )
    await session.flush()
    # 2) 再删除该用户组（不级联删除用户）
    await session.delete(group)
    await session.flush()
    return {"deleted_group_id": group_id, "reassigned_to": normal.id, "normal_group_id": normal.id}


async def move_user_to_group(session: AsyncSession, user: User, group_id: int) -> User:
    group = await get_group(session, group_id)
    user.group_id = group.id
    await session.flush()
    return user
