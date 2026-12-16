"""评论反向代理（子任务 ④，独立封装，与种子管理解耦）。

职责：
- 依据全局评论 URL 模板拼出目标地址并拉取页面；
- 移除 ``X-Frame-Options``、删除/重写 CSP 中的 ``frame-ancestors`` 限制；
- 把 HTML 中 ``href/src/action``（含 ``<base href>``）的站内相对路径重写为经
  BTInfo 代理的路径，使页面内 CSS/JS/图片等相对资源全部走代理、不产生 404；
- 目标不可达/代理失败时返回「评论加载失败」降级页面。

该模块仅暴露纯函数与拉取协程，路由层负责认证与配额，便于日后整体替换。
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote, urljoin, urlsplit

import httpx

PROXY_ASSET_PATH = "/api/comment-proxy/asset"
DEGRADED_MESSAGE = "评论加载失败"

_ATTR_RE = re.compile(
    r'(?P<pre>\b(?:href|src|action)\s*=\s*)(?P<q>["\'])(?P<url>[^"\']*)(?P<q2>["\'])',
    re.IGNORECASE,
)


def build_target_url(template: str, infohash: str) -> str:
    tpl = template or ""
    if "{infohash}" in tpl:
        return tpl.replace("{infohash}", infohash)
    return tpl.rstrip("/") + "/" + infohash


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _absolutize(url: str, target_url: str) -> Optional[str]:
    """把站内相对/协议相对路径绝对化；不可代理的协议返回 None。"""
    u = url.strip()
    if not u:
        return None
    low = u.lower()
    if low.startswith(("#", "mailto:", "javascript:", "data:", "tel:", "about:", "blob:")):
        return None
    if u.startswith("//"):
        return urlsplit(target_url).scheme + ":" + u
    if u.startswith("/"):
        return _origin(target_url) + u
    if re.match(r"^[a-z][a-z0-9+.\-]*://", low):
        return u
    return urljoin(target_url, u)


def _to_proxy(url: str, target_url: str) -> str:
    target_origin = _origin(target_url)
    abs_url = _absolutize(url, target_url)
    if abs_url is None:
        return url
    # 仅代理同源资源；外站绝对链接保持不变
    if _origin(abs_url) != target_origin and not abs_url.startswith(target_origin):
        return url
    return f"{PROXY_ASSET_PATH}?url={quote(abs_url, safe='')}"


def rewrite_html(html: str, target_url: str) -> str:
    """把 HTML 中 href/src/action 的相对路径重写为经 BTInfo 代理的路径。"""

    def _repl(m: re.Match) -> str:
        raw = m.group("url")
        new = _to_proxy(raw, target_url)
        return f"{m.group('pre')}{m.group('q')}{new}{m.group('q2')}"

    return _ATTR_RE.sub(_repl, html)


def _strip_csp_frame_ancestors(value: str) -> str:
    parts = [p.strip() for p in value.split(";")]
    kept = [p for p in parts if p and not p.lower().startswith("frame-ancestors")]
    return "; ".join(kept)


_DROP_HEADERS = {
    "x-frame-options",
    "content-length",
    "content-encoding",
    "transfer-encoding",
    "connection",
    "content-security-policy-report-only",
}


def sanitize_headers(headers: Any) -> Dict[str, str]:
    """移除 X-Frame-Options，删除 CSP frame-ancestors 限制。"""
    out: Dict[str, str] = {}
    for k, v in dict(headers).items():
        lk = k.lower()
        if lk in _DROP_HEADERS:
            continue
        if lk == "content-security-policy":
            cleaned = _strip_csp_frame_ancestors(v)
            if cleaned:
                out[k] = cleaned
            continue
        out[k] = v
    return out


def degraded_html() -> str:
    return (
        "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<title>评论</title></head><body style=\"font-family:Microsoft YaHei,Arial;"
        "display:flex;align-items:center;justify-content:center;height:100vh;margin:0;"
        "color:#888;\"><div>" + DEGRADED_MESSAGE + "</div></body></html>"
    )


async def fetch_page(target_url: str, timeout: float = 12.0) -> Tuple[int, Dict[str, str], str]:
    """拉取目标页面，返回 (status, headers, text)。异常向上抛出由调用方降级。"""
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        resp = await client.get(target_url)
        resp.raise_for_status()
        return resp.status_code, dict(resp.headers), resp.text


async def fetch_asset(url: str, timeout: float = 15.0) -> Tuple[int, Dict[str, str], bytes]:
    """拉取静态资源原始字节。"""
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        headers = {
            k: v
            for k, v in dict(resp.headers).items()
            if k.lower() not in ("content-length", "content-encoding", "transfer-encoding", "connection")
        }
        return resp.status_code, headers, resp.content
