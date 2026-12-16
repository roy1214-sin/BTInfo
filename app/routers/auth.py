"""认证路由：注册、登录、当前用户、登出。"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import AuthError
from ..models import AuthSession, User
from ..services import auth_service, quota_service


router = APIRouter(prefix="/auth", tags=["auth"])


def _user_public(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "group_id": user.group_id,
        "status": user.status,
        "is_admin": user.is_admin,
    }


@router.post("/register")
async def register(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    user = await auth_service.register(
        session,
        username=payload.get("username", ""),
        email=payload.get("email", ""),
        password=payload.get("password", ""),
        invite_code=payload.get("invite_code"),
    )
    await session.commit()
    return JSONResponse({"ok": True, "message": "注册成功", "user": _user_public(user)})


@router.post("/login")
async def login(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    identity = payload.get("username") or payload.get("email") or payload.get("identity") or ""
    token, user = await auth_service.login(session, identity, payload.get("password", ""))
    await session.commit()
    return JSONResponse({"ok": True, "token": token, "user": _user_public(user)})


@router.get("/me")
async def me(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    group = await quota_service.get_group_for_user(session, user)
    snap = await quota_service.quota_snapshot(session, user, group)
    return JSONResponse({"ok": True, "user": _user_public(user), "quota": snap})


@router.post("/logout")
async def logout(request: Request, session: AsyncSession = Depends(get_db)) -> JSONResponse:
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        token = header[len("Bearer "):].strip()
        await session.execute(delete(AuthSession).where(AuthSession.token == token))
        await session.commit()
    return JSONResponse({"ok": True, "message": "已登出"})
