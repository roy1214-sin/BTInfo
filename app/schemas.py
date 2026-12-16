"""安装向导各步骤的请求模型。"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class AdminStep(BaseModel):
    """步骤 A：管理员账号。"""

    username: str = Field(default="")
    email: str = Field(default="")
    password: str = Field(default="")


class MySQLStep(BaseModel):
    """步骤 B：MySQL 连接。"""

    host: str = Field(default="")
    port: Optional[int] = None
    database: str = Field(default="")
    user: str = Field(default="")
    password: str = Field(default="")


class LibtorrentStep(BaseModel):
    """步骤 C：libtorrent 启动必需项。"""

    connections_limit: Optional[int] = None
    listen_interfaces: str = Field(default="0.0.0.0:6881")


class QuotaStep(BaseModel):
    """步骤 D/E：用户组 / 管理员组配额。

    四项必填维度：存储空间上限、磁力链条目上限、评论查看次数上限、
    下载额度（下载次数上限 + 下载流量上限）。
    """

    storage_limit: Optional[int] = None
    magnet_limit: Optional[int] = None
    comment_view_limit: Optional[int] = None
    download_limit: Optional[int] = None
    download_traffic_limit: Optional[int] = None


# EmailStr 属于可选增强，这里做轻量校验以避免额外依赖问题
try:  # pragma: no cover
    _ = EmailStr
except Exception:  # pragma: no cover
    EmailStr = str  # type: ignore
