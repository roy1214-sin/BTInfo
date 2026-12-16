"""公告（子任务⑤）：横幅/弹窗各最多一条生效，同形态新替旧；可编辑/删除。

- GET /api/announcements/current  无需登录，返回当前生效的 banner 与 popup（登录页/工作台都用）
- GET /admin/announcements        管理端列表
- POST /admin/announcements       发布（kind 默认 banner；同 kind 旧公告置为非激活）
- PUT /admin/announcements/{id}   编辑
- DELETE /admin/announcements/{id} 删除
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_admin, get_db
from ..errors import ApiError, NotFoundError
from ..models import Announcement, User
from ..services import audit_service

router = APIRouter(tags=["announcements"])
admin_router = APIRouter(prefix="/admin", tags=["admin-announcements"])

VALID_KINDS = ("banner", "popup")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _public(a: Announcement) -> dict:
    return {
        "id": a.id,
        "kind": a.kind,
        "title": a.title,
        "content": a.content,
        "is_active": a.is_active,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    }


async def _active_of_kind(session: AsyncSession, kind: str) -> Announcement | None:
    stmt = (
        select(Announcement)
        .where(Announcement.kind == kind, Announcement.is_active.is_(True))
        .order_by(Announcement.id.desc())
    )
    return (await session.execute(stmt)).scalars().first()


@router.get("/api/announcements/current")
async def current_announcements(session: AsyncSession = Depends(get_db)) -> JSONResponse:
    banner = await _active_of_kind(session, "banner")
    popup = await _active_of_kind(session, "popup")
    return JSONResponse(
        {
            "ok": True,
            "banner": _public(banner) if banner else None,
            "popup": _public(popup) if popup else None,
        }
    )


@admin_router.get("/announcements")
async def list_announcements(session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    rows = (await session.execute(select(Announcement).order_by(Announcement.id.desc()))).scalars().all()
    return JSONResponse({"ok": True, "announcements": [_public(a) for a in rows], "count": len(rows)})


async def _publish(session: AsyncSession, kind: str, title: str, content: str) -> Announcement:
    # 同形态新替旧：旧的全部置为非激活
    await session.execute(
        update(Announcement)
        .where(Announcement.kind == kind, Announcement.is_active.is_(True))
        .values(is_active=False, updated_at=_now())
    )
    item = Announcement(kind=kind, title=title, content=content, is_active=True)
    session.add(item)
    await session.flush()
    return item


@admin_router.post("/announcements")
async def publish_announcement(payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    kind = str(payload.get("kind") or "banner").strip()
    if kind not in VALID_KINDS:
        raise ApiError("kind 仅支持 banner / popup", status_code=400, field="kind")
    title = str(payload.get("title") or "").strip()
    content = str(payload.get("content") or "")
    if not title:
        raise ApiError("公告标题不能为空", status_code=400, field="title")
    item = await _publish(session, kind, title, content)
    audit_service.add_log(session, admin, "publish_announcement", "announcement", item.id, f"kind={kind} title={title}")
    await session.commit()
    return JSONResponse({"ok": True, "message": "公告已发布", "announcement": _public(item)})


@admin_router.put("/announcements/{announcement_id}")
async def update_announcement(announcement_id: int, payload: dict = Body(default_factory=dict), session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    item = await session.get(Announcement, announcement_id)
    if item is None:
        raise NotFoundError("公告不存在")
    if "title" in payload:
        t = str(payload.get("title") or "").strip()
        if not t:
            raise ApiError("公告标题不能为空", status_code=400, field="title")
        item.title = t
    if "content" in payload:
        item.content = str(payload.get("content") or "")
    if "kind" in payload:
        kind = str(payload.get("kind") or "").strip()
        if kind not in VALID_KINDS:
            raise ApiError("kind 仅支持 banner / popup", status_code=400, field="kind")
        item.kind = kind
    if "is_active" in payload:
        item.is_active = bool(payload.get("is_active"))
    item.updated_at = _now()
    # 若编辑后变为激活，需保证同形态唯一（新替旧）
    if item.is_active:
        await session.execute(
            update(Announcement)
            .where(Announcement.kind == item.kind, Announcement.is_active.is_(True), Announcement.id != item.id)
            .values(is_active=False, updated_at=_now())
        )
    audit_service.add_log(session, admin, "update_announcement", "announcement", item.id, str(payload))
    await session.commit()
    return JSONResponse({"ok": True, "message": "公告已更新", "announcement": _public(item)})


@admin_router.delete("/announcements/{announcement_id}")
async def delete_announcement(announcement_id: int, session: AsyncSession = Depends(get_db), admin: User = Depends(get_current_admin)) -> JSONResponse:
    item = await session.get(Announcement, announcement_id)
    if item is None:
        raise NotFoundError("公告不存在")
    await session.delete(item)
    audit_service.add_log(session, admin, "delete_announcement", "announcement", announcement_id, item.title)
    await session.commit()
    return JSONResponse({"ok": True, "message": "公告已删除"})
