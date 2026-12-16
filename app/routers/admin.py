"""管理后台路由：注册模式与审批、用户组、用户配额、审计日志等。"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_admin, get_db
from ..errors import ApiError, NotFoundError
from ..models import Invitation, User, UserGroup
from ..security import hash_password
from ..services import audit_service, group_service, invite_service, settings_service
from ..services.group_service import QUOTA_FIELDS

router = APIRouter(prefix="/admin", tags=["admin"])


def _group_public(g: UserGroup) -> dict:
    return {
        "id": g.id,
        "name": g.name,
        "is_builtin": g.is_builtin,
        "group_type": g.group_type,
        "storage_limit": g.storage_limit,
        "magnet_limit": g.magnet_limit,
        "comment_view_limit": g.comment_view_limit,
        "download_limit": g.download_limit,
        "download_traffic_limit": g.download_traffic_limit,
        "comment_view_policy": g.comment_view_policy,
    }


def _user_public(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "group_id": u.group_id,
        "status": u.status,
        "is_admin": u.is_admin,
        "storage_limit": u.storage_limit,
        "magnet_limit": u.magnet_limit,
        "comment_view_limit": u.comment_view_limit,
        "download_limit": u.download_limit,
        "download_traffic_limit": u.download_traffic_limit,
        "comment_view_policy": u.comment_view_policy,
    }


# --------------------------------------------------------------- 注册模式配置
@router.get("/settings/registration")
async def get_registration_settings(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    data = {
        "mode": await settings_service.get_registration_mode(session),
        "pending_approval_limit": await settings_service.get_setting(session, settings_service.PENDING_APPROVAL_LIMIT),
        "invite_allowed_user_ids": await settings_service.get_setting(session, settings_service.INVITE_ALLOWED_USER_IDS),
        "invite_allowed_group_ids": await settings_service.get_setting(session, settings_service.INVITE_ALLOWED_GROUP_IDS),
        "invite_max_per_user": await settings_service.get_setting(session, settings_service.INVITE_MAX_PER_USER),
        "invite_max_per_group": await settings_service.get_setting(session, settings_service.INVITE_MAX_PER_GROUP),
        "comment_view_default_policy": await settings_service.get_setting(session, settings_service.COMMENT_VIEW_DEFAULT_POLICY),
    }
    return JSONResponse({"ok": True, "settings": data})


@router.put("/settings/registration")
async def update_registration_settings(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    if "mode" in payload:
        if payload["mode"] not in settings_service.VALID_MODES:
            raise ApiError(f"无效的注册模式，可选：{', '.join(settings_service.VALID_MODES)}", status_code=400, field="mode")
        await settings_service.set_setting(session, settings_service.REGISTRATION_MODE, payload["mode"])
    if "pending_approval_limit" in payload:
        await settings_service.set_setting(session, settings_service.PENDING_APPROVAL_LIMIT, payload["pending_approval_limit"])
    if "invite_allowed_user_ids" in payload:
        await settings_service.set_setting(session, settings_service.INVITE_ALLOWED_USER_IDS, payload["invite_allowed_user_ids"])
    if "invite_allowed_group_ids" in payload:
        await settings_service.set_setting(session, settings_service.INVITE_ALLOWED_GROUP_IDS, payload["invite_allowed_group_ids"])
    if "invite_max_per_user" in payload:
        await settings_service.set_setting(session, settings_service.INVITE_MAX_PER_USER, payload["invite_max_per_user"])
    if "invite_max_per_group" in payload:
        await settings_service.set_setting(session, settings_service.INVITE_MAX_PER_GROUP, payload["invite_max_per_group"])
    if "comment_view_default_policy" in payload:
        if payload["comment_view_default_policy"] not in ("on_success", "always"):
            raise ApiError("comment_view_default_policy 仅支持 on_success / always", status_code=400)
        await settings_service.set_setting(session, settings_service.COMMENT_VIEW_DEFAULT_POLICY, payload["comment_view_default_policy"])

    audit_service.add_log(session, admin, "update_registration_settings", "settings", "registration", str(payload))
    await session.commit()
    return JSONResponse({"ok": True, "message": "注册设置已更新"})


# --------------------------------------------------------------- 审批
@router.get("/pending")
async def list_pending(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    rows = (await session.execute(select(User).where(User.status == "pending"))).scalars().all()
    return JSONResponse({"ok": True, "pending": [_user_public(u) for u in rows], "count": len(rows)})


@router.post("/pending/{user_id}/approve")
async def approve_user(user_id: int, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("用户不存在")
    user.status = "normal"
    from datetime import datetime, timezone

    user.approved_at = datetime.now(timezone.utc).replace(tzinfo=None)
    audit_service.add_log(session, admin, "approve_user", "user", user.id, f"approve {user.username}")
    await session.commit()
    return JSONResponse({"ok": True, "message": "已通过审批", "user": _user_public(user)})


@router.post("/pending/{user_id}/reject")
async def reject_user(user_id: int, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("用户不存在")
    user.status = "disabled"
    audit_service.add_log(session, admin, "reject_user", "user", user.id, f"reject {user.username}")
    await session.commit()
    return JSONResponse({"ok": True, "message": "已拒绝该申请", "user": _user_public(user)})


# --------------------------------------------------------------- 用户组
@router.get("/groups")
async def list_groups(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    groups = await group_service.list_groups(session)
    return JSONResponse({"ok": True, "groups": [_group_public(g) for g in groups]})


@router.post("/groups")
async def create_group(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    group = await group_service.create_group(session, payload.get("name", ""), payload)
    audit_service.add_log(session, admin, "create_group", "user_group", group.id, group.name)
    await session.commit()
    return JSONResponse({"ok": True, "message": "用户组已创建", "group": _group_public(group)})


@router.put("/groups/{group_id}")
async def update_group(group_id: int, payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    group = await group_service.get_group(session, group_id)
    await group_service.update_group(session, group, payload)
    audit_service.add_log(session, admin, "update_group", "user_group", group.id, str(payload))
    await session.commit()
    return JSONResponse({"ok": True, "message": "用户组已更新", "group": _group_public(group)})


@router.delete("/groups/{group_id}")
async def delete_group(group_id: int, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    result = await group_service.delete_group(session, group_id)
    audit_service.add_log(session, admin, "delete_group", "user_group", group_id, f"reassigned_to={result['normal_group_id']}")
    await session.commit()
    return JSONResponse({"ok": True, "message": "用户组已删除，组内用户已迁移至普通用户组", **result})


# --------------------------------------------------------------- 用户
@router.get("/users")
async def list_users(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    rows = (await session.execute(select(User).order_by(User.id))).scalars().all()
    return JSONResponse({"ok": True, "users": [_user_public(u) for u in rows], "count": len(rows)})


@router.put("/users/{user_id}/group")
async def change_user_group(user_id: int, payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("用户不存在")
    if payload.get("group_id") is None:
        raise ApiError("group_id 必填", status_code=400, field="group_id")
    await group_service.move_user_to_group(session, user, int(payload["group_id"]))
    audit_service.add_log(session, admin, "change_user_group", "user", user.id, f"group_id={user.group_id}")
    await session.commit()
    return JSONResponse({"ok": True, "message": "用户所属组已更新", "user": _user_public(user)})


@router.put("/users/{user_id}/quota")
async def update_user_quota(user_id: int, payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("用户不存在")
    for f in QUOTA_FIELDS:
        if f in payload:
            setattr(user, f, payload[f])
    if "comment_view_policy" in payload:
        user.comment_view_policy = payload["comment_view_policy"]
    audit_service.add_log(session, admin, "update_quota", "user", user.id, str({k: payload[k] for k in payload}))
    await session.commit()
    return JSONResponse({"ok": True, "message": "用户配额已更新（下一次操作立即生效）", "user": _user_public(user)})


@router.put("/users/{user_id}")
async def update_user(user_id: int, payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    """综合编辑用户：邮箱、密码重置、状态、用户组、配额。管理员自身也可用。"""
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("用户不存在")
    changed: dict = {}
    if "email" in payload:
        email = str(payload.get("email") or "").strip()
        if "@" not in email or "." not in email.split("@")[-1]:
            raise ApiError("邮箱格式不正确", status_code=400, field="email")
        user.email = email
        changed["email"] = email
    if payload.get("password"):
        user.password_hash = hash_password(str(payload["password"]))
        changed["password"] = "******"
    if "status" in payload:
        st = str(payload.get("status") or "")
        if st not in ("normal", "pending", "disabled"):
            raise ApiError("status 仅支持 normal / pending / disabled", status_code=400, field="status")
        user.status = st
        changed["status"] = st
    if payload.get("group_id") is not None:
        await group_service.move_user_to_group(session, user, int(payload["group_id"]))
        changed["group_id"] = user.group_id
    for f in QUOTA_FIELDS:
        if f in payload:
            setattr(user, f, payload[f])
            changed[f] = payload[f]
    if "comment_view_policy" in payload:
        user.comment_view_policy = payload["comment_view_policy"]
        changed["comment_view_policy"] = payload["comment_view_policy"]
    audit_service.add_log(session, admin, "update_user", "user", user.id, str(changed))
    await session.commit()
    return JSONResponse({"ok": True, "message": "用户已更新", "user": _user_public(user)})


@router.delete("/users/{user_id}")
async def delete_user(user_id: int, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("用户不存在")
    if user.id == admin.id:
        raise ApiError("不能删除当前登录的管理员自身", status_code=400)
    username = user.username
    await session.delete(user)
    audit_service.add_log(session, admin, "delete_user", "user", user_id, f"deleted {username}")
    await session.commit()
    return JSONResponse({"ok": True, "message": "用户已删除", "deleted_id": user_id})


# --------------------------------------------------------------- DHT / Tracker 配置
@router.put("/dht-tracker-config")
async def update_dht_tracker_config(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    await settings_service.set_setting(session, "dht_tracker_config", payload)
    audit_service.add_log(session, admin, "update_dht_tracker_config", "config", "dht_tracker", str(payload))
    await session.commit()
    return JSONResponse({"ok": True, "message": "DHT/Tracker 配置已更新"})


# --------------------------------------------------------------- 审计日志（只读）
@router.get("/audit-logs")
async def get_audit_logs(limit: int = 200, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    logs = await audit_service.list_logs(session, limit)
    return JSONResponse({
        "ok": True,
        "logs": [
            {
                "id": l.id,
                "operator_id": l.operator_id,
                "operator_username": l.operator_username,
                "action": l.action,
                "target_type": l.target_type,
                "target_id": l.target_id,
                "detail": l.detail,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ],
        "count": len(logs),
    })


# --------------------------------------------------------------- 邀请管理（管理员全站视图）
def _inv_public(inv: Invitation) -> dict:
    return {
        "id": inv.id,
        "code": inv.code,
        "creator_user_id": inv.creator_user_id,
        "max_uses": inv.max_uses,
        "used_count": inv.used_count,
        "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
        "enabled": inv.enabled,
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
    }


@router.get("/invitations")
async def admin_list_invitations(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    rows = await invite_service.list_invites(session, None)
    return JSONResponse({"ok": True, "invitations": [_inv_public(i) for i in rows], "count": len(rows)})


@router.put("/invitations/{invitation_id}")
async def admin_update_invitation(invitation_id: int, payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    inv = await session.get(Invitation, invitation_id)
    if inv is None:
        raise NotFoundError("邀请不存在")
    if "enabled" in payload:
        inv.enabled = bool(payload["enabled"])
    if "max_uses" in payload:
        try:
            mu = int(payload["max_uses"])
        except (TypeError, ValueError):
            raise ApiError("max_uses 需为整数", status_code=400, field="max_uses")
        if mu <= 0:
            raise ApiError("max_uses 必须大于 0", status_code=400, field="max_uses")
        inv.max_uses = mu
    audit_service.add_log(session, admin, "update_invitation", "invitation", inv.id, str(payload))
    await session.commit()
    return JSONResponse({"ok": True, "message": "邀请已更新", "invitation": _inv_public(inv)})


@router.delete("/invitations/{invitation_id}")
async def admin_delete_invitation(invitation_id: int, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    inv = await session.get(Invitation, invitation_id)
    if inv is None:
        raise NotFoundError("邀请不存在")
    await session.delete(inv)
    audit_service.add_log(session, admin, "delete_invitation", "invitation", invitation_id, "")
    await session.commit()
    return JSONResponse({"ok": True, "message": "邀请已删除", "deleted_id": invitation_id})


# --------------------------------------------------------------- 系统设置（SMTP / 验证码 / 邮箱验证）
async def _smtp_public(session: AsyncSession) -> dict:
    pwd = await settings_service.get_setting(session, settings_service.SMTP_PASSWORD) or ""
    return {
        "host": await settings_service.get_setting(session, settings_service.SMTP_HOST),
        "port": await settings_service.get_setting(session, settings_service.SMTP_PORT),
        "user": await settings_service.get_setting(session, settings_service.SMTP_USER),
        "from_addr": await settings_service.get_setting(session, settings_service.SMTP_FROM),
        "use_tls": await settings_service.get_setting(session, settings_service.SMTP_USE_TLS),
        "password": settings_service.SMTP_PASSWORD_MASK if pwd else "",
    }


@router.get("/system-settings")
async def get_system_settings(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    smtp = await _smtp_public(session)
    return JSONResponse({
        "ok": True,
        "settings": {
            "smtp": smtp,
            "captcha_enabled": bool(await settings_service.get_setting(session, settings_service.CAPTCHA_ENABLED)),
            "email_verification_enabled": bool(await settings_service.get_setting(session, settings_service.EMAIL_VERIFICATION_ENABLED)),
        },
    })


@router.put("/system-settings")
async def update_system_settings(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    smtp = payload.get("smtp") if isinstance(payload.get("smtp"), dict) else payload
    if "host" in smtp:
        await settings_service.set_setting(session, settings_service.SMTP_HOST, str(smtp.get("host") or ""))
    if "port" in smtp:
        try:
            port = int(smtp.get("port"))
        except (TypeError, ValueError):
            raise ApiError("SMTP 端口需为整数", status_code=400, field="port")
        await settings_service.set_setting(session, settings_service.SMTP_PORT, port)
    if "user" in smtp:
        await settings_service.set_setting(session, settings_service.SMTP_USER, str(smtp.get("user") or ""))
    if "from_addr" in smtp:
        await settings_service.set_setting(session, settings_service.SMTP_FROM, str(smtp.get("from_addr") or ""))
    if "use_tls" in smtp:
        await settings_service.set_setting(session, settings_service.SMTP_USE_TLS, bool(smtp.get("use_tls")))
    if "password" in smtp:
        pwd = smtp.get("password")
        # 密码只写不读：收到脱敏占位符时忽略，不覆盖真实密码
        if pwd not in (None, "", settings_service.SMTP_PASSWORD_MASK):
            await settings_service.set_setting(session, settings_service.SMTP_PASSWORD, str(pwd))
    if "captcha_enabled" in payload:
        await settings_service.set_setting(session, settings_service.CAPTCHA_ENABLED, bool(payload["captcha_enabled"]))
    if "email_verification_enabled" in payload:
        await settings_service.set_setting(session, settings_service.EMAIL_VERIFICATION_ENABLED, bool(payload["email_verification_enabled"]))
    audit_service.add_log(session, admin, "update_system_settings", "settings", "system", "smtp/security updated")
    await session.commit()
    return JSONResponse({"ok": True, "message": "系统设置已更新", "settings": {"smtp": await _smtp_public(session)}})
