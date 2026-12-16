"""邀请链接路由：生成与查询。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..models import User
from ..services import auth_service, invite_service, quota_service, settings_service


router = APIRouter(prefix="/invitations", tags=["invitations"])


def _inv_public(inv) -> dict:
    return {
        "id": inv.id,
        "code": inv.code,
        "creator_user_id": inv.creator_user_id,
        "max_uses": inv.max_uses,
        "used_count": inv.used_count,
        "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
        "enabled": inv.enabled,
    }


@router.post("")
async def create_invitation(payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    group = await quota_service.get_group_for_user(session, user)
    allowed_user_ids = await settings_service.get_setting(session, settings_service.INVITE_ALLOWED_USER_IDS) or []
    allowed_group_ids = await settings_service.get_setting(session, settings_service.INVITE_ALLOWED_GROUP_IDS) or []
    max_per_user = await settings_service.get_setting(session, settings_service.INVITE_MAX_PER_USER) or 0
    max_per_group = await settings_service.get_setting(session, settings_service.INVITE_MAX_PER_GROUP) or 0

    expires_at = None
    if payload.get("expires_at"):
        try:
            expires_at = datetime.fromisoformat(payload["expires_at"])
            if expires_at.tzinfo is not None:
                expires_at = expires_at.astimezone(timezone.utc).replace(tzinfo=None)
        except ValueError:
            from ..errors import ApiError

            raise ApiError("expires_at 需为 ISO8601 时间", status_code=400, field="expires_at")
    elif payload.get("expires_in_hours"):
        expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=int(payload["expires_in_hours"]))

    invite = await invite_service.create_invite(
        session,
        creator=user,
        group=group,
        max_uses=int(payload.get("max_uses") or 1),
        expires_at=expires_at,
        allowed_user_ids=allowed_user_ids,
        allowed_group_ids=allowed_group_ids,
        max_per_user=int(max_per_user),
        max_per_group=int(max_per_group),
    )
    await session.commit()
    return JSONResponse({"ok": True, "message": "邀请链接已生成", "invitation": _inv_public(invite)})


@router.get("")
async def list_invitations(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    is_admin = await auth_service.is_admin_user(session, user)
    rows = await invite_service.list_invites(session, None if is_admin else user.id)
    return JSONResponse({"ok": True, "invitations": [_inv_public(i) for i in rows], "count": len(rows)})
