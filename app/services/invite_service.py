"""邀请链接服务：生成权限、有效期、次数上限、校验与消费。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import ApiError, ForbiddenError, NotFoundError
from ..models import Invitation, User, UserGroup
from ..security import generate_invite_code


async def create_invite(
    session: AsyncSession,
    creator: User,
    group: Optional[UserGroup],
    max_uses: int = 1,
    expires_at: Optional[datetime] = None,
    allowed_user_ids: Optional[List[int]] = None,
    allowed_group_ids: Optional[List[int]] = None,
    max_per_user: int = 0,
    max_per_group: int = 0,
) -> Invitation:
    if max_uses is None or int(max_uses) <= 0:
        raise ApiError("使用次数上限必须大于 0", status_code=400, field="max_uses")
    max_uses = int(max_uses)
    allowed_user_ids = allowed_user_ids or []
    allowed_group_ids = allowed_group_ids or []

    is_admin = creator.is_admin or (group is not None and group.group_type == "admin")

    if not is_admin:
        allowed = False
        if creator.id in allowed_user_ids:
            cnt = int((await session.execute(
                select(func.count(Invitation.id)).where(Invitation.creator_user_id == creator.id)
            )).scalar_one())
            if max_per_user and cnt >= max_per_user:
                raise ForbiddenError("已达个人可生成邀请数量上限")
            allowed = True
        elif group is not None and group.id in allowed_group_ids:
            cnt = int((await session.execute(
                select(func.count(Invitation.id))
                .select_from(Invitation)
                .join(User, User.id == Invitation.creator_user_id)
                .where(User.group_id == group.id)
            )).scalar_one())
            if max_per_group and cnt >= max_per_group:
                raise ForbiddenError("该用户组可生成邀请数量已达上限")
            allowed = True
        if not allowed:
            raise ForbiddenError("无权生成邀请链接")

    invite = Invitation(
        code=generate_invite_code(),
        creator_user_id=creator.id,
        max_uses=max_uses,
        used_count=0,
        expires_at=expires_at,
        enabled=True,
    )
    session.add(invite)
    await session.flush()
    return invite


async def validate_invite(session: AsyncSession, code: str) -> Invitation:
    inv = (
        await session.execute(select(Invitation).where(Invitation.code == code))
    ).scalars().first()
    if inv is None:
        raise NotFoundError("邀请码无效")
    if not inv.enabled:
        raise ForbiddenError("邀请链接已停用")
    if inv.expires_at is not None and inv.expires_at < datetime.now(timezone.utc).replace(tzinfo=None):
        raise ForbiddenError("邀请链接已过期")
    if inv.used_count >= inv.max_uses:
        raise ForbiddenError("邀请链接使用次数已用完")
    return inv


async def list_invites(session: AsyncSession, creator_id: Optional[int] = None) -> List[Invitation]:
    stmt = select(Invitation).order_by(Invitation.id.desc())
    if creator_id is not None:
        stmt = stmt.where(Invitation.creator_user_id == creator_id)
    return list((await session.execute(stmt)).scalars().all())
