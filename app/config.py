"""全局配置与安装状态管理。

负责保存/加载安装向导完成状态及最终生效的配置（MySQL 连接、libtorrent 参数、
用户组配额等）。安装完成状态既写入本地配置文件（作为中间件快速判定依据），
也写入数据库（作为持久化记录）。
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = INSTANCE_DIR / "setup_config.json"


class AppConfig:
    """进程内单例，保存最终生效配置与向导完成标记。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.completed: bool = False
        self.admin: Optional[Dict[str, Any]] = None
        self.mysql: Optional[Dict[str, Any]] = None
        self.libtorrent: Optional[Dict[str, Any]] = None
        self.user_quota: Optional[Dict[str, Any]] = None
        self.admin_quota: Optional[Dict[str, Any]] = None
        self.completed_at: Optional[str] = None
        self._load()

    # ------------------------------------------------------------------ 加载
    def _load(self) -> None:
        if not CONFIG_FILE.exists():
            return
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            return
        self.completed = bool(data.get("completed", False))
        self.admin = data.get("admin")
        self.mysql = data.get("mysql")
        self.libtorrent = data.get("libtorrent")
        self.user_quota = data.get("user_quota")
        self.admin_quota = data.get("admin_quota")
        self.completed_at = data.get("completed_at")

    # ------------------------------------------------------------------ 保存
    def to_dict(self) -> Dict[str, Any]:
        return {
            "completed": self.completed,
            "admin": self.admin,
            "mysql": self.mysql,
            "libtorrent": self.libtorrent,
            "user_quota": self.user_quota,
            "admin_quota": self.admin_quota,
            "completed_at": self.completed_at,
        }

    def save(self) -> None:
        with self._lock:
            tmp = CONFIG_FILE.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(CONFIG_FILE)

    def apply_result(self, result: Dict[str, Any]) -> None:
        """把安装向导最终结果写入配置并持久化。"""
        with self._lock:
            self.admin = result.get("admin")
            self.mysql = result.get("mysql")
            self.libtorrent = result.get("libtorrent")
            self.user_quota = result.get("user_quota")
            self.admin_quota = result.get("admin_quota")
            self.completed_at = result.get("completed_at")
            self.completed = True
            self.save()

    def reload(self) -> None:
        """清空后重新从文件加载（用于测试隔离）。"""
        with self._lock:
            self.completed = False
            self.admin = None
            self.mysql = None
            self.libtorrent = None
            self.user_quota = None
            self.admin_quota = None
            self.completed_at = None
            self._load()


# 全局单例
app_config = AppConfig()
