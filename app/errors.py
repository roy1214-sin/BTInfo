"""统一 API 异常。"""

from __future__ import annotations

from typing import Optional


class ApiError(Exception):
    def __init__(self, message: str, status_code: int = 400, field: Optional[str] = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.field = field

    def to_dict(self) -> dict:
        return {"ok": False, "message": self.message, "field": self.field}


class QuotaError(ApiError):
    """配额不足。统一文案，不暴露具体配额类型。"""

    def __init__(self) -> None:
        super().__init__("剩余配额不足", status_code=403, field=None)


class AuthError(ApiError):
    def __init__(self, message: str = "未认证或登录已失效") -> None:
        super().__init__(message, status_code=401)


class ForbiddenError(ApiError):
    def __init__(self, message: str = "无权限执行该操作") -> None:
        super().__init__(message, status_code=403)


class NotFoundError(ApiError):
    def __init__(self, message: str = "目标不存在") -> None:
        super().__init__(message, status_code=404)


class ConflictError(ApiError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=409)
