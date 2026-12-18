"""个人空间种子管理路由（子任务 ④）。

覆盖：文件夹（内置不可改名/删除）、上传、列表、详情、重命名（仅 DB）、
下载（Content-Disposition 用 DB 显示名）、文件树、tracker、infohash 判定、
保存（含一键舍弃）、健康度与 peer 列表。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Body, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

import libtorrent as lt

from ..deps import get_current_user, get_db
from ..errors import ApiError, ForbiddenError, NotFoundError
from ..models import Record, Torrent, TorrentFolder, User
from ..services import (
    auth_service,
    health_service,
    libtorrent_service,
    quota_service,
    torrent_service,
    tracker_service,
)

router = APIRouter(prefix="/seeds", tags=["seeds"])

BUILTIN_FOLDERS = {"upload": "上传种子", "converted": "转换种子"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _folder_public(f: TorrentFolder) -> dict:
    return {
        "id": f.id,
        "name": f.name,
        "folder_type": f.folder_type,
        "is_builtin": f.is_builtin,
    }


def _torrent_public(t: Torrent) -> dict:
    return {
        "id": t.id,
        "folder_id": t.folder_id,
        "internal_id": t.internal_id,
        "display_name": t.display_name,
        "info_hash": t.info_hash,
        "size_bytes": t.size_bytes,
        "torrent_path": t.torrent_path,
        "download_url": f"/seeds/{t.id}/download",
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


async def _ensure_folders(session: AsyncSession, user_id: int) -> dict:
    """确保内置「上传种子」「转换种子」文件夹存在（幂等）。"""
    rows = (
        await session.execute(
            select(TorrentFolder).where(TorrentFolder.user_id == user_id)
        )
    ).scalars().all()
    by_type = {r.folder_type: r for r in rows if r.is_builtin}
    created = False
    for ftype, name in BUILTIN_FOLDERS.items():
        if ftype not in by_type:
            f = TorrentFolder(
                user_id=user_id, name=name, folder_type=ftype, is_builtin=True
            )
            session.add(f)
            await session.flush()
            by_type[ftype] = f
            created = True
    if created:
        await session.commit()
    return by_type


async def _get_torrent(session: AsyncSession, user: User, tid: int) -> Torrent:
    t = await session.get(Torrent, tid)
    if t is None:
        raise NotFoundError("种子不存在")
    if t.user_id != user.id and not await auth_service.is_admin_user(session, user):
        raise ForbiddenError("无权访问该种子")
    return t


def _read_work(t: Torrent) -> bytes:
    from pathlib import Path

    p = Path(t.torrent_path)
    if not p.exists():
        raise NotFoundError("种子文件已丢失")
    return p.read_bytes()


# --------------------------------------------------------------- 文件夹
@router.get("/folders")
async def list_folders(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    await _ensure_folders(session, user.id)
    rows = (
        await session.execute(
            select(TorrentFolder).where(TorrentFolder.user_id == user.id).order_by(TorrentFolder.id)
        )
    ).scalars().all()
    return JSONResponse({"ok": True, "folders": [_folder_public(f) for f in rows], "count": len(rows)})


@router.post("/folders")
async def create_folder(payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ApiError("文件夹名称不能为空", status_code=400, field="name")
    await _ensure_folders(session, user.id)
    dup = (
        await session.execute(
            select(TorrentFolder).where(
                TorrentFolder.user_id == user.id, TorrentFolder.name == name
            )
        )
    ).scalars().first()
    if dup is not None:
        raise ApiError("同名文件夹已存在", status_code=409, field="name")
    f = TorrentFolder(user_id=user.id, name=name, folder_type="custom", is_builtin=False)
    session.add(f)
    await session.commit()
    return JSONResponse({"ok": True, "message": "文件夹已创建", "folder": _folder_public(f)})


@router.patch("/folders/{folder_id}")
async def rename_folder(folder_id: int, payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    f = await session.get(TorrentFolder, folder_id)
    if f is None or f.user_id != user.id:
        raise NotFoundError("文件夹不存在")
    if f.is_builtin:
        raise ForbiddenError("内置文件夹不可改名")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ApiError("文件夹名称不能为空", status_code=400, field="name")
    f.name = name
    await session.commit()
    return JSONResponse({"ok": True, "message": "文件夹已重命名", "folder": _folder_public(f)})


@router.delete("/folders/{folder_id}")
async def delete_folder(folder_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    f = await session.get(TorrentFolder, folder_id)
    if f is None or f.user_id != user.id:
        raise NotFoundError("文件夹不存在")
    if f.is_builtin:
        raise ForbiddenError("内置文件夹不可删除")
    await session.execute(update(Torrent).where(Torrent.folder_id == folder_id).values(folder_id=None))
    await session.delete(f)
    await session.commit()
    return JSONResponse({"ok": True, "message": "文件夹已删除，种子已移至未分类"})


# --------------------------------------------------------------- 本站启用 Tracker
@router.get("/effective-trackers")
async def get_site_effective_trackers(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    """返回本站当前启用/生效的 tracker 列表（去重），供种子编辑页一键导入。"""
    trackers = await tracker_service.get_effective_trackers(session)
    return JSONResponse({"ok": True, "count": len(trackers), "trackers": trackers})


# --------------------------------------------------------------- 上传
@router.post("/upload")
async def upload_torrent(
    file: UploadFile = File(...),
    folder_id: Optional[int] = Form(None),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> JSONResponse:
    data = await file.read()
    if not data:
        raise ApiError("上传文件为空", status_code=400, field="file")
    try:
        summary = torrent_service.torrent_summary(data)
    except Exception:  # noqa: BLE001
        raise ApiError("不是合法的 .torrent 文件", status_code=400, field="file")

    group = await quota_service.get_group_for_user(session, user)
    # 存储配额按 .torrent 文件实际字节数计（与种子内容大小无关）
    await quota_service.enforce_create(session, user, group, "torrent", amount=len(data))

    folders = await _ensure_folders(session, user.id)
    fid = folders["upload"].id
    if folder_id is not None:
        f = await session.get(TorrentFolder, folder_id)
        if f is None or f.user_id != user.id:
            raise NotFoundError("目标文件夹不存在")
        fid = f.id

    internal_id = torrent_service.new_internal_id()
    wp = torrent_service.work_path(user.id, internal_id)
    op = torrent_service.orig_path(user.id, internal_id)
    wp.write_bytes(data)
    op.write_bytes(data)

    display = (file.filename or f"{summary['name']}.torrent").strip() or f"{summary['name']}.torrent"
    t = Torrent(
        user_id=user.id,
        folder_id=fid,
        internal_id=internal_id,
        display_name=display,
        info_hash=summary["info_hash"],
        size_bytes=summary["size_bytes"],
        torrent_path=str(wp),
    )
    session.add(t)
    session.add(Record(user_id=user.id, record_type="torrent", title=display[:250], size_bytes=len(data)))
    await session.commit()
    return JSONResponse(
        {
            "ok": True,
            "message": "上传成功",
            "torrent": _torrent_public(t),
            "files": summary["files"],
            "trackers": summary["trackers"],
        }
    )


# --------------------------------------------------------------- 列表 / 详情
@router.get("")
async def list_torrents(folder_id: Optional[int] = None, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    await _ensure_folders(session, user.id)
    stmt = select(Torrent).where(Torrent.user_id == user.id).order_by(Torrent.id.desc())
    if folder_id is not None:
        stmt = stmt.where(Torrent.folder_id == folder_id)
    rows = (await session.execute(stmt)).scalars().all()
    return JSONResponse({"ok": True, "torrents": [_torrent_public(t) for t in rows], "count": len(rows)})


@router.get("/{torrent_id}")
async def get_torrent(torrent_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    t = await _get_torrent(session, user, torrent_id)
    data = _read_work(t)
    summary = torrent_service.torrent_summary(data)
    return JSONResponse({"ok": True, "torrent": _torrent_public(t), "files": summary["files"], "trackers": summary["trackers"]})


@router.patch("/{torrent_id}")
async def update_torrent(torrent_id: int, payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    """更新种子显示名和/或所属文件夹。

    支持字段：
    - display_name: 重命名（非空）
    - folder_id: 移动到目标文件夹；传 null 表示未分类，校验文件夹属于当前用户
    """
    t = await _get_torrent(session, user, torrent_id)
    changed = False

    if "display_name" in payload:
        name = str(payload.get("display_name") or "").strip()
        if not name:
            raise ApiError("种子显示名不能为空", status_code=400, field="display_name")
        t.display_name = name
        changed = True

    if "folder_id" in payload:
        raw = payload.get("folder_id")
        if raw is None or raw == "":
            t.folder_id = None
        else:
            try:
                fid = int(raw)
            except (TypeError, ValueError):
                raise ApiError("目标文件夹无效", status_code=400, field="folder_id")
            f = await session.get(TorrentFolder, fid)
            if f is None or f.user_id != user.id:
                raise NotFoundError("目标文件夹不存在")
            t.folder_id = fid
        changed = True

    if not changed:
        raise ApiError("没有需要更新的字段", status_code=400)

    t.updated_at = _now()
    session.add(
        Record(
            user_id=user.id,
            record_type="seed_edit",
            title=f"编辑种子：{t.display_name}"[:250],
            size_bytes=0,
        )
    )
    await session.commit()
    return JSONResponse({"ok": True, "message": "种子已更新", "torrent": _torrent_public(t)})


@router.delete("/{torrent_id}")
async def delete_torrent(torrent_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    t = await _get_torrent(session, user, torrent_id)
    from pathlib import Path

    for p in (Path(t.torrent_path), torrent_service.orig_path(t.user_id, t.internal_id)):
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass
    await session.delete(t)
    await session.commit()
    return JSONResponse({"ok": True, "message": "种子已删除", "deleted_id": torrent_id})


@router.get("/{torrent_id}/download")
async def download_torrent(torrent_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    t = await _get_torrent(session, user, torrent_id)
    from pathlib import Path

    p = Path(t.torrent_path)
    if not p.exists():
        raise NotFoundError("种子文件已丢失")
    return FileResponse(str(p), media_type="application/x-bittorrent", filename=t.display_name)


# --------------------------------------------------------------- 文件树 / tracker
@router.get("/{torrent_id}/files")
async def get_files(torrent_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    t = await _get_torrent(session, user, torrent_id)
    summary = torrent_service.torrent_summary(_read_work(t))
    return JSONResponse({"ok": True, "files": summary["files"], "piece_length": summary["piece_length"], "info_hash": summary["info_hash"]})


@router.get("/{torrent_id}/trackers")
async def get_trackers(torrent_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    t = await _get_torrent(session, user, torrent_id)
    summary = torrent_service.torrent_summary(_read_work(t))
    return JSONResponse({"ok": True, "trackers": summary["trackers"], "info_hash": summary["info_hash"]})


# --------------------------------------------------------------- infohash 判定 / 保存
@router.post("/{torrent_id}/preview")
async def preview_changes(torrent_id: int, payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    t = await _get_torrent(session, user, torrent_id)
    try:
        result = torrent_service.preview_info_change(_read_work(t), payload)
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)
    return JSONResponse({"ok": True, **result})


@router.post("/{torrent_id}/save")
async def save_torrent(torrent_id: int, payload: dict = Body(default_factory=dict), user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    t = await _get_torrent(session, user, torrent_id)
    data = _read_work(t)
    orig = None
    op = torrent_service.orig_path(t.user_id, t.internal_id)
    if op.exists():
        orig = op.read_bytes()
    try:
        result = torrent_service.perform_save(data, payload, orig_data=orig)
    except ValueError as exc:
        raise ApiError(str(exc), status_code=400)

    from pathlib import Path

    Path(t.torrent_path).write_bytes(result["data"])
    if result["info_hash"] != t.info_hash:
        t.info_hash = result["info_hash"]
    t.updated_at = _now()
    session.add(
        Record(
            user_id=user.id,
            record_type="seed_edit",
            title=f"编辑种子：{t.display_name}"[:250],
            size_bytes=0,
        )
    )
    await session.commit()

    result.pop("data", None)
    result["torrent"] = _torrent_public(t)
    return JSONResponse({"ok": True, **result})


# --------------------------------------------------------------- 健康度 / peers
@router.get("/{torrent_id}/health")
async def get_health(torrent_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    t = await _get_torrent(session, user, torrent_id)
    data = _read_work(t)
    ti = lt.torrent_info(data)
    files = torrent_service.read_files(ti)
    ses = libtorrent_service.get_session()
    handle = health_service.find_handle(ses, t.info_hash)
    bitmaps = health_service.peer_bitmaps_from_handle(handle)
    coverage = health_service.compute_file_coverage(files, int(ti.piece_length()), bitmaps)
    for c in coverage:
        c["health"] = c["complete_peers"]
    return JSONResponse(
        {
            "ok": True,
            "active": handle is not None,
            "peer_count": len(bitmaps),
            "piece_length": int(ti.piece_length()),
            "files": coverage,
            "note": "活跃 swarm 下位图来自 handle.get_peer_info()；无连接时覆盖数为 0",
        }
    )


@router.get("/{torrent_id}/peers")
async def get_peers(torrent_id: int, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> JSONResponse:
    t = await _get_torrent(session, user, torrent_id)
    ses = libtorrent_service.get_session()
    handle = health_service.find_handle(ses, t.info_hash)
    peers = health_service.peers_from_handle(handle)
    return JSONResponse({"ok": True, "active": handle is not None, "peers": peers, "count": len(peers)})
