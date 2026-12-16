"""审计日志服务。"""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AuditLog, User


def add_log(
    session: AsyncSession,
    operator: Optional[User],
    action: str,
    target_type: str = "",
    target_id: str = "",
    detail: str = "",
) -> AuditLog:
    log = AuditLog(
        operator_id=(operator.id if operator else None),
        operator_username=(operator.username if operator else "system"),
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        detail=detail,
    )
    session.add(log)
    return log


async def list_logs(session: AsyncSession, limit: int = 200) -> List[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    return list((await session.execute(stmt)).scalars().all())
