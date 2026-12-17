"""SQLAlchemy 异步引擎与数据模型。

连接池参数按要求显式写死：pool_size=5、max_overflow=8、pool_recycle=3600、
pool_pre_ping=True。连接参数来自安装向导（支持任意主机/端口/库/用户/密码）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote_plus

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 显式写死的连接池参数
POOL_SIZE = 5
MAX_OVERFLOW = 8
POOL_RECYCLE = 3600
POOL_PRE_PING = True


class Base(DeclarativeBase):
    pass


class SystemSetting(Base):
    """键值系统设置表。安装完成标记与最终配置均落库于此。"""

    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    skey: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    svalue: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )


def build_url(mysql: dict) -> URL:
    """根据向导填写的参数构造异步连接 URL（参数经过转义）。"""
    return URL.create(
        drivername="mysql+asyncmy",
        username=mysql["user"],
        password=mysql["password"],
        host=mysql["host"],
        port=int(mysql["port"]),
        database=mysql["database"],
        query={"charset": "utf8mb4"},
    )


def make_engine(mysql: dict) -> AsyncEngine:
    """创建异步引擎，连接池参数显式写死。"""
    return create_async_engine(
        build_url(mysql),
        pool_size=POOL_SIZE,
        max_overflow=MAX_OVERFLOW,
        pool_recycle=POOL_RECYCLE,
        pool_pre_ping=POOL_PRE_PING,
        # MySQL 8 默认 caching_sha2_password：非 TLS 连接下 asyncmy 需要允许获取服务端
        # 公钥，否则报 2061（Public key retrieval is not allowed over an insecure connection）。
        # 加上此项后，即便 MySQL 重装/账号回到 caching_sha2_password 也能正常认证，
        # 不依赖把账号改成 mysql_native_password。
        connect_args={"allow_public_key_retrieval": True},
        echo=False,
    )


class Database:
    """全局数据库句柄（安装完成后初始化）。"""

    def __init__(self) -> None:
        self.engine: Optional[AsyncEngine] = None
        self.sessionmaker: Optional[async_sessionmaker[AsyncSession]] = None

    def init(self, mysql: dict) -> AsyncEngine:
        self.engine = make_engine(mysql)
        self.sessionmaker = async_sessionmaker(
            self.engine, expire_on_commit=False, class_=AsyncSession
        )
        return self.engine

    async def create_all(self) -> None:
        if self.engine is None:
            raise RuntimeError("数据库引擎尚未初始化")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def dispose(self) -> None:
        if self.engine is not None:
            await self.engine.dispose()
            self.engine = None
            self.sessionmaker = None

    @property
    def ready(self) -> bool:
        return self.engine is not None


# 全局单例
database = Database()


async def get_session():
    """FastAPI 依赖：提供一个异步会话。"""
    if database.sessionmaker is None:
        raise RuntimeError("数据库未初始化")
    async with database.sessionmaker() as session:
        yield session
