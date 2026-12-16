"""认证与注册服务：四种注册模式、审批、登录、令牌校验。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import ApiError, AuthError, ConflictError, ForbiddenError
from ..models import AuthSession, User, UserGroup
from ..security import generate_token, hash_password, verify_password
from . import group_service, invite_service, settings_service

TOKEN_TTL = timedelta(days=7)


def _validate_basic(username: str, email: str, password: str) -> None:
    if not (username or "").strip():
        raise ApiError("用户名不能为空", status_code=400, field="username")
    if not (email or "").strip() or "@" not in email:
        raise ApiError("邮箱格式不正确", status_code=400, field="email")
    if not password or len(password) < 6:
        raise ApiError("密码长度至少 6 位", status_code=400, field="password")


async def _find_by_identity(session: AsyncSession, username: str) -> Optional[User]:
    return (
        await session.execute(select(User).where(User.username == username))
    ).scalars().first()


async def register(
    session: AsyncSession,
    username: str,
    email: str,
    password: str,
    invite_code: Optional[str] = None,
) -> User:
    username = (username or "").strip()
    email = (email or "").strip()
    _validate_basic(username, email, password)

    mode = await settings_service.get_registration_mode(session)
    if mode == "closed":
        raise ForbiddenError("注册已关闭")

    # 唯一性校验
    dup = (
        await session.execute(
            select(User).where(or_(User.username == username, User.email == email))
        )
    ).scalars().first()
    if dup is not None:
        raise ConflictError("用户名或邮箱已被占用")

    status = "normal"
    invitation = None

    if mode == "approval":
        limit = await settings_service.get_setting(session, settings_service.PENDING_APPROVAL_LIMIT)
        pending_count = int(
            (await session.execute(
                select(func.count(User.id)).where(User.status == "pending")
            )).scalar_one()
        )
        if limit is not None and pending_count >= int(limit):
            raise ForbiddenError("待审批请求已达上限，注册入口暂时关闭，请待现有请求处理后再试")
        status = "pending"
    elif mode == "invite":
        if not invite_code:
            raise ApiError("邀请链接注册需提供邀请码", status_code=400, field="invite_code")
        invitation = await invite_service.validate_invite(session, invite_code)

    normal_group = await group_service.get_normal_group(session)
    if normal_group is None:
        ids = await group_service.ensure_builtin_groups(session)
        normal_group = await group_service.get_group(session, ids["normal"])

    user = User(
        username=username,
        email=email,
        password_hash=hash_password(password),
        group_id=normal_group.id,
        status=status,
        is_admin=False,
    )
    session.add(user)
    await session.flush()

    if invitation is not None:
        invitation.used_count += 1
        await session.flush()

    return user


async def login(session: AsyncSession, identity: str, password: str) -> tuple[str, User]:
    identity = (identity or "").strip()
    if not identity or not password:
        raise ApiError("请输入账号与密码", status_code=400)
    user = (
        await session.execute(
            select(User).where(or_(User.username == identity, User.email == identity))
        )
    ).scalars().first()
    if user is None or not verify_password(password, user.password_hash):
        raise AuthError("用户名或密码错误")
    if user.status == "disabled":
        raise ForbiddenError("账号已被禁用")
    if user.status == "pending":
        raise ForbiddenError("账号待审批，暂不可登录")

    token = generate_token()
    sess = AuthSession(
        token=token,
        user_id=user.id,
        expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + TOKEN_TTL,
    )
    session.add(sess)
    await session.flush()
    return token, user


async def authenticate(session: AsyncSession, token: str) -> User:
    if not token:
        raise AuthError()
    auth_sess = (
        await session.execute(select(AuthSession).where(AuthSession.token == token))
    ).scalars().first()
    if auth_sess is None:
        raise AuthError()
    if auth_sess.expires_at is not None and auth_sess.expires_at < datetime.now(timezone.utc).replace(tzinfo=None):
        raise AuthError("登录已过期")
    user = await session.get(User, auth_sess.user_id)
    if user is None:
        raise AuthError()
    if user.status == "disabled":
        raise ForbiddenError("账号已被禁用")
    return user


async def is_admin_user(session: AsyncSession, user: User) -> bool:
    if user.is_admin:
        return True
    if user.group_id is None:
        return False
    group = await session.get(UserGroup, user.group_id)
    return bool(group is not None and group.group_type == "admin")
