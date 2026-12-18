"""子任务 ② 业务数据模型：用户、用户组、邀请、审计日志、记录、登录会话。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class UserGroup(Base):
    """用户组。内置普通用户组(group_type=normal)与管理员组(group_type=admin)不可删除。"""

    __tablename__ = "user_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    group_type: Mapped[str] = mapped_column(String(16), default="normal", nullable=False)

    storage_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    magnet_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    comment_view_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    download_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    download_traffic_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    # 评论查看扣次策略：on_success（仅成功扣次，默认） / always（失败也扣次）
    comment_view_policy: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class User(Base):
    """用户。用户级配额字段为空表示「未单独设置」，回落到用户组配额。"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    group_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("user_groups.id", ondelete="SET NULL"), nullable=True
    )

    # 用户级配额（可空 = 未单独设置）
    storage_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    magnet_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    comment_view_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    download_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    download_traffic_limit: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    comment_view_policy: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # 状态：normal（正常）/ pending（待审批）/ disabled（禁用）
    status: Mapped[str] = mapped_column(String(16), default="normal", nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class Invitation(Base):
    """邀请链接/邀请码。"""

    __tablename__ = "invitations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    creator_user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    max_uses: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class AuditLog(Base):
    """管理员关键操作审计日志。"""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    operator_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    operator_username: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    target_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False, index=True)


class Record(Base):
    """最小「已有记录」模型：用于配额/删除测试。

    record_type: torrent（上传种子）/ magnet（磁力链任务）/ comment_view（评论查看）/ download（下载）
    """

    __tablename__ = "records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    record_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class AuthSession(Base):
    """登录会话（Bearer Token）。"""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class MagnetTask(Base):
    """磁力链 -> 种子 转换任务。失败任务保留、不自动删除。"""

    __tablename__ = "magnet_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    magnet_uri: Mapped[str] = mapped_column(Text, nullable=False)
    info_hash: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    label: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    file_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # pending / fetching / completed / failed
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False, index=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    torrent_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=120, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class TrackerPool(Base):
    """生效 Tracker 集合（由所有启用来源解析结果合并去重后的快照）。"""

    __tablename__ = "tracker_pool"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    url: Mapped[str] = mapped_column(String(512), unique=True, nullable=False, index=True)
    source: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class TrackerSource(Base):
    """Tracker 来源：URL 拉取 / 手动粘贴 / 上传文件导入，多来源、可单独刷新与启停。

    trackers_json 保存该来源最近一次解析出的 tracker 列表（JSON 数组字符串）；
    所有启用来源的并集（去重）写入 tracker_pool 作为「生效集合」，供磁力链转换注入。
    """

    __tablename__ = "tracker_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    # url（拉取 content 作为 URL）/ manual（content 即粘贴文本）/ file（content 即文件文本）
    source_type: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    parse_format: Mapped[str] = mapped_column(String(16), default="lines", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    trackers_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    last_refresh_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_refresh_status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    last_refresh_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class TorrentFolder(Base):
    """个人空间文件夹。内置 上传种子/转换种子 不可改名删除。"""

    __tablename__ = "torrent_folders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    folder_type: Mapped[str] = mapped_column(String(16), default="custom", nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class Torrent(Base):
    """用户空间中的种子。磁盘路径用内部 ID；用户可见文件名只存 DB。"""

    __tablename__ = "torrents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    folder_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("torrent_folders.id", ondelete="SET NULL"), nullable=True, index=True
    )
    internal_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    info_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    torrent_path: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class Announcement(Base):
    """公告：横幅(banner)/弹窗(popup) 各最多一条生效，同形态新替旧。"""

    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), default="banner", nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class DhtBootstrap(Base):
    """DHT bootstrap 节点：可自定义增删改启停；内置节点（builtin=True）不可删除，仅可停用。"""

    __tablename__ = "dht_bootstraps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    node: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
