"""安装完成后的持久化：写数据库、启动 libtorrent、落盘配置。"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import bcrypt
from sqlalchemy import select

from ..config import app_config
from ..db import SystemSetting, database
from ..models import User
from . import group_service, libtorrent_service


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


async def _upsert(session, key: str, value: str) -> None:
    existing = await session.execute(select(SystemSetting).where(SystemSetting.skey == key))
    row = existing.scalar_one_or_none()
    if row is None:
        session.add(SystemSetting(skey=key, svalue=value))
    else:
        row.svalue = value
        row.updated_at = datetime.now(timezone.utc)


async def finalize(state) -> dict:
    """把向导收集的完整配置写入数据库并锁定向导。"""
    completed_at = datetime.now(timezone.utc).isoformat()

    result = {
        "admin": {
            "username": state.admin["username"],
            "email": state.admin["email"],
            "password_hash": _hash_password(state.admin["password"]),
        },
        "mysql": dict(state.mysql),
        "libtorrent": dict(state.libtorrent),
        "user_quota": dict(state.user_quota),
        "admin_quota": dict(state.admin_quota),
        "completed_at": completed_at,
    }

    # 数据库连接与建表（连接参数已在前置步骤真实测试通过）
    database.init(result["mysql"])
    await database.create_all()

    settings = {
        "setup_completed": "true",
        "setup_completed_at": completed_at,
        "admin_username": result["admin"]["username"],
        "admin_email": result["admin"]["email"],
        "admin_password_hash": result["admin"]["password_hash"],
        "mysql_host": str(result["mysql"]["host"]),
        "mysql_port": str(result["mysql"]["port"]),
        "mysql_database": result["mysql"]["database"],
        "mysql_user": result["mysql"]["user"],
        "libtorrent_connections_limit": str(result["libtorrent"]["connections_limit"]),
        "libtorrent_listen_interfaces": result["libtorrent"]["listen_interfaces"],
        "user_quota": json.dumps(result["user_quota"], ensure_ascii=False),
        "admin_quota": json.dumps(result["admin_quota"], ensure_ascii=False),
    }

    if database.sessionmaker is not None:
        async with database.sessionmaker() as session:
            for key, value in settings.items():
                await _upsert(session, key, value)
            await session.commit()

    # 子任务②：种入内置用户组（普通用户组/管理员组，使用向导配额）并创建管理员用户
    if database.sessionmaker is not None:
        async with database.sessionmaker() as session:
            ids = await group_service.ensure_builtin_groups(
                session,
                normal_quota=result["user_quota"],
                admin_quota=result["admin_quota"],
            )
            existing_admin = (
                await session.execute(select(User).where(User.username == result["admin"]["username"]))
            ).scalars().first()
            if existing_admin is None:
                session.add(
                    User(
                        username=result["admin"]["username"],
                        email=result["admin"]["email"],
                        password_hash=result["admin"]["password_hash"],
                        group_id=ids["admin"],
                        status="normal",
                        is_admin=True,
                    )
                )
            await session.commit()

    # 启动 libtorrent 会话（逐项启动各子系统）
    libtorrent_service.init_global_session(
        connections_limit=int(result["libtorrent"]["connections_limit"]),
        listen_interfaces=result["libtorrent"]["listen_interfaces"],
    )

    # 落盘配置并标记完成（中间件判定依据）
    app_config.apply_result(result)
    return result
