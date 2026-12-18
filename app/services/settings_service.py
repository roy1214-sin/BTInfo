"""系统键值设置（复用 system_settings 表）。

注册模式、待审批上限、邀请权限、评论查看全局默认策略等均存于此。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import SystemSetting

# 键名常量
REGISTRATION_MODE = "registration_mode"
PENDING_APPROVAL_LIMIT = "pending_approval_limit"
INVITE_ALLOWED_USER_IDS = "invite_allowed_user_ids"
INVITE_ALLOWED_GROUP_IDS = "invite_allowed_group_ids"
INVITE_MAX_PER_USER = "invite_max_per_user"
INVITE_MAX_PER_GROUP = "invite_max_per_group"
COMMENT_VIEW_DEFAULT_POLICY = "comment_view_default_policy"

# 子任务③：磁力链转换 / Tracker / DHT
MAGNET_FETCH_TIMEOUT = "magnet_fetch_timeout"

# 磁力链转换 · 网络高级选项（全部默认关闭/0，关闭时行为与历史一致）
MAGNET_FORCE_TCP = "magnet_force_tcp"
MAGNET_PROTOCOL_ENCRYPTION = "magnet_protocol_encryption"
MAGNET_AUTO_RETRY = "magnet_auto_retry"
MAGNET_RETRY_COUNT = "magnet_retry_count"
MAGNET_ADAPTIVE_TIMEOUT = "magnet_adaptive_timeout"
TRACKER_SOURCE_URL = "tracker_source_url"
TRACKER_PARSE_FORMAT = "tracker_parse_format"
TRACKER_REFRESH_INTERVAL = "tracker_refresh_interval"
DHT_CONFIG = "dht_config"

# 子任务④：评论代理
COMMENT_URL_TEMPLATE = "comment_url_template"
DEFAULT_COMMENT_URL_TEMPLATE = "https://www.xytalk.net/ext/bitcomet/zh_tw/{infohash}"

# 子任务⑤：SMTP / 验证码 / 邮箱验证开关
SMTP_HOST = "smtp_host"
SMTP_PORT = "smtp_port"
SMTP_USER = "smtp_user"
SMTP_PASSWORD = "smtp_password"
SMTP_FROM = "smtp_from"
SMTP_USE_TLS = "smtp_use_tls"
CAPTCHA_ENABLED = "captcha_enabled"
EMAIL_VERIFICATION_ENABLED = "email_verification_enabled"
SMTP_PASSWORD_MASK = "******"

VALID_MODES = ("open", "approval", "closed", "invite")

DEFAULTS: dict[str, Any] = {
    REGISTRATION_MODE: "closed",
    PENDING_APPROVAL_LIMIT: None,
    INVITE_ALLOWED_USER_IDS: [],
    INVITE_ALLOWED_GROUP_IDS: [],
    INVITE_MAX_PER_USER: 5,
    INVITE_MAX_PER_GROUP: 0,
    COMMENT_VIEW_DEFAULT_POLICY: "on_success",
    MAGNET_FETCH_TIMEOUT: 120,
    MAGNET_FORCE_TCP: False,
    MAGNET_PROTOCOL_ENCRYPTION: False,
    MAGNET_AUTO_RETRY: False,
    MAGNET_RETRY_COUNT: 2,
    MAGNET_ADAPTIVE_TIMEOUT: False,
    TRACKER_SOURCE_URL: "",
    TRACKER_PARSE_FORMAT: "lines",
    TRACKER_REFRESH_INTERVAL: 86400,
    DHT_CONFIG: {},
    COMMENT_URL_TEMPLATE: DEFAULT_COMMENT_URL_TEMPLATE,
    SMTP_HOST: "",
    SMTP_PORT: 587,
    SMTP_USER: "",
    SMTP_PASSWORD: "",
    SMTP_FROM: "",
    SMTP_USE_TLS: True,
    CAPTCHA_ENABLED: False,
    EMAIL_VERIFICATION_ENABLED: False,
}


async def get_setting(session: AsyncSession, key: str, default: Any = "__default__") -> Any:
    row = (await session.execute(select(SystemSetting).where(SystemSetting.skey == key))).scalar_one_or_none()
    if row is None:
        return DEFAULTS.get(key) if default == "__default__" else default
    val = row.svalue
    try:
        return json.loads(val)
    except (ValueError, TypeError):
        return val


async def set_setting(session: AsyncSession, key: str, value: Any) -> None:
    sval = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    row = (await session.execute(select(SystemSetting).where(SystemSetting.skey == key))).scalar_one_or_none()
    if row is None:
        session.add(SystemSetting(skey=key, svalue=sval))
    else:
        row.svalue = sval
        row.updated_at = datetime.now(timezone.utc)


async def get_registration_mode(session: AsyncSession) -> str:
    mode = await get_setting(session, REGISTRATION_MODE)
    return mode if mode in VALID_MODES else "closed"


async def get_comment_view_default_policy(session: AsyncSession) -> str:
    policy = await get_setting(session, COMMENT_VIEW_DEFAULT_POLICY)
    return policy if policy in ("on_success", "always") else "on_success"


async def get_magnet_network_settings(session: AsyncSession) -> dict:
    """读取磁力转种「网络高级选项」，缺省时全部为关闭/0/保持现状。"""
    try:
        retry_count = int(await get_setting(session, MAGNET_RETRY_COUNT) or 0)
    except (TypeError, ValueError):
        retry_count = 2
    if retry_count < 0:
        retry_count = 0
    return {
        "force_tcp": bool(await get_setting(session, MAGNET_FORCE_TCP)),
        "protocol_encryption": bool(await get_setting(session, MAGNET_PROTOCOL_ENCRYPTION)),
        "auto_retry": bool(await get_setting(session, MAGNET_AUTO_RETRY)),
        "retry_count": retry_count,
        "adaptive_timeout": bool(await get_setting(session, MAGNET_ADAPTIVE_TIMEOUT)),
    }
