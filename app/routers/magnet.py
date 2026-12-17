"""磁力链 -> 种子：提交任务、轮询状态、下载 .torrent、修改标签。"""

from __future__ import annotations

import os
import re
from pathlib import Path

from fastapi import APIRouter, Body, Depends
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..deps import get_current_user, get_db
from ..errors import ApiError, ForbiddenError, NotFoundError
from ..models import MagnetTask, Record, User
from ..services import magnet_service, quota_service, settings_service

router = APIRouter(prefix="/magnet", tags=["magnet"])

STATUS_LABEL = {
    "pending": "排队中",
    "fetching": "获取中",
    "completed": "已完成",
    "failed": "获取失败",
}


def _task_public(t: MagnetTask) -> dict:
    return {
        "id": t.id,
        "status": t.status,
        "status_label": STATUS_LABEL.get(t.status, t.status),
        "label": t.label,
        "magnet_uri": t.magnet_uri,
        "file_name": t.file_name,
        "info_hash": t.info_hash,
        "error_message": t.error_message,
        "timeout_seconds": t.timeout_seconds,
        "torrent_available": bool(t.torrent_path and os.path.exists(t.torrent_path)),
        "download_url": f"/magnet/tasks/{t.id}/download" if t.status == "completed" else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
    }


def _magnet_name(magnet: str) -> str:
    # 从 magnet 的 dn 参数取显示名，取不到则用 info hash 片段
    for part in magnet.split("&"):
        if part.startswith("dn="):
            return part[3:][:200]
    return magnet[:200]


_HEX40 = re.compile(r"^[0-9a-fA-F]{40}$")
_BASE32_32 = re.compile(r"^[A-Za-z2-7]{32}$")


def normalize_magnet(value: str) -> str:
    """把输入规范化为磁力链：裸 infohash（40 hex / 32 base32）自动转 magnet。"""
    v = (value or "").strip()
    if v.startswith("magnet:?"):
        return v
    if _HEX40.match(v) or _BASE32_32.match(v):
        return f"magnet:?xt=urn:btih:{v}"
    return ""


@router.post("/tasks")
async def submit_task(payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    raw = str(payload.get("magnet_uri") or "").strip()
    magnet_uri = normalize_magnet(raw)
    if not magnet_uri:
        raise ApiError(
            "请输入磁力链（以 magnet:? 开头）或 40 位 infohash / 32 位 base32",
            status_code=400,
            field="magnet_uri",
        )

    # 条目配额闸门（失败也扣，故在提交时即扣减并落一条 magnet 记录）
    group = await quota_service.get_group_for_user(session, user)
    await quota_service.enforce_create(session, user, group, "magnet", amount=1)

    timeout = await settings_service.get_setting(session, settings_service.MAGNET_FETCH_TIMEOUT)
    try:
        timeout = int(timeout or 120)
    except (TypeError, ValueError):
        timeout = 120

    task = MagnetTask(
        user_id=user.id,
        magnet_uri=magnet_uri,
        status="pending",
        timeout_seconds=timeout,
        label=str(payload.get("label") or _magnet_name(magnet_uri)),
    )
    session.add(task)
    session.add(Record(user_id=user.id, record_type="magnet", title=magnet_uri[:250], size_bytes=0))
    await session.commit()
    task_id = task.id

    magnet_service.spawn_conversion(task_id)
    return JSONResponse({"ok": True, "message": "任务已提交", "task_id": task_id, "status": "pending"})


@router.get("/tasks")
async def list_tasks(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    from ..services import auth_service

    is_admin = await auth_service.is_admin_user(session, user)
    stmt = select(MagnetTask).order_by(MagnetTask.id.desc())
    if not is_admin:
        stmt = stmt.where(MagnetTask.user_id == user.id)
    rows = (await session.execute(stmt)).scalars().all()
    return JSONResponse({"ok": True, "tasks": [_task_public(t) for t in rows], "count": len(rows)})


async def _get_task(session: AsyncSession, user: User, task_id: int) -> MagnetTask:
    from ..services import auth_service

    task = await session.get(MagnetTask, task_id)
    if task is None:
        raise NotFoundError("任务不存在")
    if task.user_id != user.id and not await auth_service.is_admin_user(session, user):
        raise ForbiddenError("无权访问该任务")
    return task


@router.get("/tasks/{task_id}")
async def get_task(task_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    task = await _get_task(session, user, task_id)
    return JSONResponse({"ok": True, "task": _task_public(task)})


@router.get("/tasks/{task_id}/download")
async def download_torrent(task_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    task = await _get_task(session, user, task_id)
    if task.status != "completed" or not task.torrent_path or not os.path.exists(task.torrent_path):
        raise NotFoundError("种子文件尚未生成")
    filename = task.file_name or Path(task.torrent_path).name
    if not filename.endswith(".torrent"):
        filename += ".torrent"
    return FileResponse(task.torrent_path, media_type="application/x-bittorrent", filename=filename)


@router.patch("/tasks/{task_id}")
async def update_label(task_id: int, payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    task = await _get_task(session, user, task_id)
    if "label" in payload:
        label = str(payload["label"]).strip()
        if not label:
            raise ApiError("标签不能为空", status_code=400, field="label")
        task.label = label
        await session.commit()
    return JSONResponse({"ok": True, "message": "标签已更新", "task": _task_public(task)})
