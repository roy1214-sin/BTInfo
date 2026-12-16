"""最小业务入口：查看已有记录、新增类动作（受配额限制）、删除（始终允许）。

这些入口用于验证配额服务；子任务 ③④ 会以真实业务替换。
"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ForbiddenError, NotFoundError
from ..models import Record, User
from ..services import auth_service, quota_service, settings_service


router = APIRouter(prefix="/records", tags=["records"])

RECORD_TYPES = ("torrent", "magnet", "comment_view", "download")


def _rec(r: Record) -> dict:
    return {
        "id": r.id,
        "user_id": r.user_id,
        "record_type": r.record_type,
        "title": r.title,
        "size_bytes": r.size_bytes,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


async def _group(session: AsyncSession, user: User):
    return await quota_service.get_group_for_user(session, user)


@router.get("")
async def list_records(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    # 查看已有记录不受配额限制
    rows = (
        await session.execute(
            select(Record).where(Record.user_id == user.id).order_by(Record.id.desc())
        )
    ).scalars().all()
    return JSONResponse({"ok": True, "records": [_rec(r) for r in rows], "count": len(rows)})


@router.post("/torrent")
async def create_torrent(payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    size = int(payload.get("size_bytes") or 0)
    group = await _group(session, user)
    await quota_service.enforce_create(session, user, group, "torrent", amount=size)
    rec = Record(user_id=user.id, record_type="torrent", title=str(payload.get("title") or "torrent"), size_bytes=size)
    session.add(rec)
    await session.commit()
    return JSONResponse({"ok": True, "message": "上传种子成功", "record": _rec(rec)})


@router.post("/magnet")
async def create_magnet(payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    group = await _group(session, user)
    await quota_service.enforce_create(session, user, group, "magnet", amount=1)
    rec = Record(user_id=user.id, record_type="magnet", title=str(payload.get("title") or "magnet"), size_bytes=0)
    session.add(rec)
    await session.commit()
    return JSONResponse({"ok": True, "message": "提交磁力链任务成功", "record": _rec(rec)})


@router.post("/comment_view")
async def create_comment_view(payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    """评论查看：按次数计量，扣次策略用户级 > 用户组级 > 全局默认。

    success 表示本次查看是否成功；若策略为 always 则失败也扣次，on_success 仅成功扣次。
    """
    success = bool(payload.get("success", True))
    group = await _group(session, user)
    default_policy = await settings_service.get_comment_view_default_policy(session)
    policy, source = quota_service.resolve_comment_policy(user, group, default_policy)
    consume = success or policy == "always"

    if not consume:
        return JSONResponse({
            "ok": True,
            "consumed": False,
            "policy": policy,
            "policy_source": source,
            "message": "查看失败且策略为仅成功扣次，未消耗配额",
        })

    await quota_service.enforce_create(session, user, group, "comment_view", amount=1)
    rec = Record(user_id=user.id, record_type="comment_view", title=str(payload.get("title") or "comment_view"), size_bytes=0)
    session.add(rec)
    await session.commit()
    return JSONResponse({
        "ok": True,
        "consumed": True,
        "policy": policy,
        "policy_source": source,
        "message": "评论查看成功，已扣除一次配额",
        "record": _rec(rec),
    })


@router.delete("/{record_id}")
async def delete_record(record_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    # 删除始终允许，不受配额约束
    rec = await session.get(Record, record_id)
    if rec is None:
        raise NotFoundError("记录不存在")
    if rec.user_id != user.id and not await auth_service.is_admin_user(session, user):
        raise ForbiddenError("无权删除他人记录")
    await session.delete(rec)
    await session.commit()
    return JSONResponse({"ok": True, "message": "删除成功", "deleted_id": record_id})
