"""记录入口：查看已有记录、删除（始终允许，不受配额约束）。

历史上用于验证配额服务的新增动作（POST /records/torrent、/records/magnet、
/records/comment_view）已由真实业务路由（种子管理 / 磁力链 / 评论反代）替代，
故移除这些占位接口，仅保留列表与删除。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ForbiddenError, NotFoundError
from ..models import Record, User
from ..services import auth_service


router = APIRouter(prefix="/records", tags=["records"])

RECORD_TYPES = ("torrent", "magnet", "comment_view", "download", "seed_edit")


def _rec(r: Record) -> dict:
    return {
        "id": r.id,
        "user_id": r.user_id,
        "record_type": r.record_type,
        "title": r.title,
        "size_bytes": r.size_bytes,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.get("")
async def list_records(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    # 查看已有记录不受配额限制
    rows = (
        await session.execute(
            select(Record).where(Record.user_id == user.id).order_by(Record.id.desc())
        )
    ).scalars().all()
    return JSONResponse({"ok": True, "records": [_rec(r) for r in rows], "count": len(rows)})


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
