"""FastAPI 依赖：数据库会话、当前用户、管理员校验。"""

from __future__ import annotations

from typing import AsyncGenerator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .db import database
from .errors import AuthError, ForbiddenError
from .models import User
from .services import auth_service


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    if database.sessionmaker is None:
        raise RuntimeError("数据库未初始化")
    async with database.sessionmaker() as session:
        yield session


def _extract_bearer(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        return header[len("Bearer "):].strip()
    return ""


async def get_current_user(
    request: Request, session: AsyncSession = Depends(get_db)
) -> User:
    token = _extract_bearer(request)
    if not token:
        raise AuthError()
    return await auth_service.authenticate(session, token)


async def get_current_admin(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)
) -> User:
    if not await auth_service.is_admin_user(session, user):
        raise ForbiddenError("需要管理员权限")
    return user
