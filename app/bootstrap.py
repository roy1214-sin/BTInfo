"""启动引导：确保业务表存在并种入内置用户组、默认设置。

幂等，可在应用启动或测试准备时调用。
"""

from __future__ import annotations

from . import models  # noqa: F401  确保 ORM 模型注册到 Base.metadata
from .db import database
from .services import dht_bootstrap_service, group_service, settings_service, tracker_service


async def ensure_schema_and_seed() -> None:
    if not database.ready:
        raise RuntimeError("数据库引擎尚未初始化")
    await database.create_all()
    if database.sessionmaker is None:
        return
    async with database.sessionmaker() as session:
        ids = await group_service.ensure_builtin_groups(session)
        # 初始化默认设置（仅当键不存在时写入），便于后台读取
        for key in (
            settings_service.REGISTRATION_MODE,
            settings_service.PENDING_APPROVAL_LIMIT,
            settings_service.COMMENT_VIEW_DEFAULT_POLICY,
        ):
            existing = await settings_service.get_setting(session, key, default=None)
            if existing is None and key in settings_service.DEFAULTS:
                await settings_service.set_setting(session, key, settings_service.DEFAULTS[key])
        # 内置默认：公共 trackers 来源 + DHT bootstrap 节点（幂等、按值去重，开箱即用）
        await tracker_service.ensure_builtin_trackers(session)
        await dht_bootstrap_service.ensure_builtin_bootstraps(session)
        await session.commit()
    return ids
