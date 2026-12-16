"""真实 MySQL 连接测试。

使用 asyncmy 驱动按用户提供的任意主机/端口/库/用户名/密码建立真实连接，
执行 SELECT 1 验证可用性。绝不使用「只检查字段非空」的假测试。
"""

from __future__ import annotations

from typing import Tuple

import asyncmy


class MySQLTestResult:
    def __init__(self, ok: bool, message: str, version: str = "") -> None:
        self.ok = ok
        self.message = message
        self.version = version

    def to_dict(self) -> dict:
        return {"ok": self.ok, "message": self.message, "version": self.version}


async def test_connection(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
    timeout: int = 8,
) -> MySQLTestResult:
    """真实发起一次连接并执行 SELECT 1。

    成功返回 ok=True 并带服务器版本；失败返回 ok=False 与明确原因。
    """
    conn = None
    try:
        conn = await asyncmy.connect(
            host=host,
            port=int(port),
            db=database,
            user=user,
            password=password,
            connect_timeout=timeout,
        )
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1")
            row = await cur.fetchone()
            await cur.execute("SELECT VERSION()")
            ver_row = await cur.fetchone()
        version = ver_row[0] if ver_row else ""
        if row and row[0] == 1:
            return MySQLTestResult(True, f"连接成功，服务器版本 {version}", version)
        return MySQLTestResult(False, "连接已建立但测试查询返回异常结果")
    except asyncmy.errors.OperationalError as exc:
        code = exc.args[0] if exc.args else ""
        detail = exc.args[1] if len(exc.args) > 1 else str(exc)
        return MySQLTestResult(False, f"连接失败（错误码 {code}）：{detail}")
    except Exception as exc:  # noqa: BLE001
        return MySQLTestResult(False, f"连接失败：{type(exc).__name__}: {exc}")
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


def require_fields(data: dict, fields: dict) -> Tuple[bool, str]:
    """校验必填字段。fields: {字段名: 中文标签}。"""
    missing = []
    for key, label in fields.items():
        value = data.get(key)
        if value is None or (isinstance(value, str) and value.strip() == ""):
            missing.append(label)
    if missing:
        return False, "以下必填项不能为空：" + "、".join(missing)
    return True, ""
