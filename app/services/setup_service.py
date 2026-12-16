"""安装向导状态机与各步骤校验。

步骤顺序：admin -> mysql -> libtorrent -> user_quota -> admin_quota -> done。
每一步都严格校验必填项；MySQL 步骤必须真实连接测试通过才允许推进；不允许跳过。
向导完成后锁定，拒绝任何重入。
"""

from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional

from ..config import app_config
from . import mysql_tester
from .mysql_tester import require_fields

STEPS: List[str] = ["admin", "mysql", "libtorrent", "user_quota", "admin_quota"]

STEP_TITLES = {
    "admin": "步骤 A：管理员账号",
    "mysql": "步骤 B：MySQL 连接",
    "libtorrent": "步骤 C：libtorrent 启动必需项",
    "user_quota": "步骤 D：普通用户组配额",
    "admin_quota": "步骤 E：管理员组配额",
    "done": "安装完成",
}


class SetupError(Exception):
    """向导校验/流程错误，携带 HTTP 状态码。"""

    def __init__(self, message: str, status_code: int = 400, field: Optional[str] = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.field = field

    def to_dict(self) -> dict:
        return {"ok": False, "message": self.message, "field": self.field}


class SetupState:
    """首次安装向导的进程内状态。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.step: str = "admin"
            self.admin: Optional[Dict[str, Any]] = None
            self.mysql: Optional[Dict[str, Any]] = None
            self.libtorrent: Optional[Dict[str, Any]] = None
            self.user_quota: Optional[Dict[str, Any]] = None
            self.admin_quota: Optional[Dict[str, Any]] = None

    # -------------------------------------------------------------- 状态查询
    def current_step(self) -> str:
        if app_config.completed:
            return "done"
        return self.step

    def snapshot(self) -> Dict[str, Any]:
        return {
            "step": self.current_step(),
            "locked": app_config.completed,
            "completed_steps": self._completed_steps(),
        }

    def _completed_steps(self) -> List[str]:
        done = []
        if self.admin:
            done.append("admin")
        if self.mysql:
            done.append("mysql")
        if self.libtorrent:
            done.append("libtorrent")
        if self.user_quota:
            done.append("user_quota")
        if self.admin_quota:
            done.append("admin_quota")
        return done

    # -------------------------------------------------------------- 流程守卫
    def _ensure_not_locked(self) -> None:
        if app_config.completed:
            raise SetupError("安装向导已完成并锁定，如需修改请前往管理后台。", status_code=403)

    def _ensure_current(self, expected: str) -> None:
        if self.step != expected:
            raise SetupError(
                f"当前应完成「{STEP_TITLES.get(self.step, self.step)}」，不能跳过或乱序提交。",
                status_code=409,
            )

    # -------------------------------------------------------------- 步骤 A
    def submit_admin(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._ensure_not_locked()
            self._ensure_current("admin")
            ok, msg = require_fields(
                {k: data.get(k) for k in ("username", "email", "password")},
                {"username": "用户名", "email": "邮箱", "password": "密码"},
            )
            if not ok:
                raise SetupError(msg, status_code=400)
            username = str(data["username"]).strip()
            email = str(data["email"]).strip()
            password = str(data["password"])
            if "@" not in email or "." not in email.split("@")[-1]:
                raise SetupError("邮箱格式不正确。", status_code=400, field="email")
            if len(password) < 6:
                raise SetupError("密码长度至少 6 位。", status_code=400, field="password")
            self.admin = {"username": username, "email": email, "password": password}
            self.step = "mysql"
            return {"ok": True, "step": self.step, "message": "管理员账号已保存。"}

    # -------------------------------------------------------------- 步骤 B
    async def submit_mysql(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._ensure_not_locked()
            if self.admin is None:
                raise SetupError("请先完成管理员账号步骤。", status_code=409)
            self._ensure_current("mysql")

        ok, msg = require_fields(
            {
                "host": data.get("host"),
                "port": data.get("port"),
                "database": data.get("database"),
                "user": data.get("user"),
                "password": data.get("password"),
            },
            {
                "host": "主机",
                "port": "端口",
                "database": "数据库名",
                "user": "用户名",
                "password": "密码",
            },
        )
        if not ok:
            raise SetupError(msg, status_code=400)

        try:
            port = int(data["port"])
        except (TypeError, ValueError):
            raise SetupError("端口必须是数字。", status_code=400, field="port")
        if not (1 <= port <= 65535):
            raise SetupError("端口需在 1-65535 之间。", status_code=400, field="port")

        # 真实连接测试：不通过则阻断，不推进
        result = await mysql_tester.test_connection(
            host=str(data["host"]).strip(),
            port=port,
            database=str(data["database"]).strip(),
            user=str(data["user"]).strip(),
            password=str(data["password"]),
        )
        if not result.ok:
            raise SetupError(
                f"MySQL 连接测试未通过：{result.message}",
                status_code=400,
                field="mysql",
            )

        with self._lock:
            self.mysql = {
                "host": str(data["host"]).strip(),
                "port": port,
                "database": str(data["database"]).strip(),
                "user": str(data["user"]).strip(),
                "password": str(data["password"]),
            }
            self.step = "libtorrent"
            return {
                "ok": True,
                "step": self.step,
                "message": f"MySQL 连接测试通过（{result.version}）。",
            }

    # -------------------------------------------------------------- 步骤 C
    def submit_libtorrent(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._ensure_not_locked()
            if self.mysql is None:
                raise SetupError("请先完成 MySQL 连接步骤。", status_code=409)
            self._ensure_current("libtorrent")

            raw = data.get("connections_limit")
            if raw is None or (isinstance(raw, str) and raw.strip() == ""):
                raise SetupError("connections_limit 必填。", status_code=400, field="connections_limit")
            try:
                connections_limit = int(raw)
            except (TypeError, ValueError):
                raise SetupError("connections_limit 必须是整数。", status_code=400, field="connections_limit")
            if connections_limit <= 0:
                raise SetupError("connections_limit 必须大于 0。", status_code=400, field="connections_limit")
            if not (50 <= connections_limit <= 200):
                # 建议范围 50-200，超出仅提示不阻断
                warning = "（提示：建议取值范围 50-200）"
            else:
                warning = ""
            listen_interfaces = str(data.get("listen_interfaces") or "0.0.0.0:6881").strip()
            if "0.0.0.0:6881" not in listen_interfaces:
                listen_interfaces = "0.0.0.0:6881"

            self.libtorrent = {
                "connections_limit": connections_limit,
                "listen_interfaces": listen_interfaces,
            }
            # 立即初始化一次会话，验证 libtorrent 可正常工作
            from . import libtorrent_service

            libtorrent_service.init_global_session(connections_limit, listen_interfaces)
            self.step = "user_quota"
            return {
                "ok": True,
                "step": self.step,
                "message": f"libtorrent 配置已保存（connections_limit={connections_limit}）{warning}",
            }

    # -------------------------------------------------------------- 步骤 D
    def _validate_quota(self, data: Dict[str, Any], label: str) -> Dict[str, int]:
        fields = {
            "storage_limit": "存储空间上限",
            "magnet_limit": "磁力链条目上限",
            "comment_view_limit": "评论查看次数上限",
            "download_limit": "下载次数上限",
            "download_traffic_limit": "下载流量上限",
        }
        ok, msg = require_fields({k: data.get(k) for k in fields}, fields)
        if not ok:
            raise SetupError(f"{label}：{msg}", status_code=400)
        result: Dict[str, int] = {}
        for key, name in fields.items():
            try:
                val = int(data[key])
            except (TypeError, ValueError):
                raise SetupError(f"{label}：{name}必须是整数。", status_code=400, field=key)
            if val < 0:
                raise SetupError(f"{label}：{name}不能为负数。", status_code=400, field=key)
            result[key] = val
        return result

    def submit_user_quota(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._ensure_not_locked()
            if self.libtorrent is None:
                raise SetupError("请先完成 libtorrent 配置步骤。", status_code=409)
            self._ensure_current("user_quota")
            self.user_quota = self._validate_quota(data, "普通用户组配额")
            self.step = "admin_quota"
            return {"ok": True, "step": self.step, "message": "普通用户组配额已保存。"}

    # -------------------------------------------------------------- 步骤 E
    def submit_admin_quota(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._ensure_not_locked()
            if self.user_quota is None:
                raise SetupError("请先完成普通用户组配额步骤。", status_code=409)
            self._ensure_current("admin_quota")
            self.admin_quota = self._validate_quota(data, "管理员组配额")
        return {"ok": True, "step": "admin_quota", "message": "管理员组配额已保存，准备完成安装。"}

    def validate_complete_ready(self) -> None:
        missing = []
        if not self.admin:
            missing.append("管理员账号")
        if not self.mysql:
            missing.append("MySQL 连接")
        if not self.libtorrent:
            missing.append("libtorrent 配置")
        if not self.user_quota:
            missing.append("普通用户组配额")
        if not self.admin_quota:
            missing.append("管理员组配额")
        if missing:
            raise SetupError("以下步骤尚未完成：" + "、".join(missing), status_code=400)


# 全局单例
setup_state = SetupState()
