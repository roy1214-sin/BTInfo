"""SPA 托管（子任务⑤）：把前端构建产物对外提供，且不吞掉既有 API 与 /setup。

- GET /                     -> static/index.html
- GET /sw.js                -> static/sw.js（根路径可访问，scope '/' 才可拦截导航）
- GET /manifest.webmanifest -> static/manifest.webmanifest
- GET /offline.html         -> static/offline.html
- 其它前端路由未命中静态文件 -> 回退 static/index.html
- /api/*、/setup*、/static/*、/docs 等不被 SPA 回退吞掉
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response

BASE_DIR = Path(__file__).resolve().parents[2]
STATIC_DIR = BASE_DIR / "static"

router = APIRouter(tags=["spa"])

_FALLBACK_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>BTInfo</title>
<meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="font-family:Microsoft YaHei,Arial;max-width:720px;margin:40px auto;">
<h1>BTInfo</h1><p>BitTorrent 信息管理与磁力链转种子平台。</p>
<p>前端尚未构建（请在前端工程执行 npm run build）。</p>
</body></html>"""

_EXCLUDE_FIRST = {"api", "setup", "static", "docs", "redoc", "openapi.json", "assets"}


def _index_response():
    idx = STATIC_DIR / "index.html"
    if idx.exists():
        return FileResponse(str(idx), media_type="text/html")
    return HTMLResponse(content=_FALLBACK_HTML)


@router.get("/")
async def spa_index():
    return _index_response()


@router.get("/sw.js")
async def service_worker():
    p = STATIC_DIR / "sw.js"
    if not p.exists():
        raise HTTPException(status_code=404, detail="sw.js 尚未构建")
    return FileResponse(str(p), media_type="application/javascript")


@router.get("/manifest.webmanifest")
async def manifest():
    p = STATIC_DIR / "manifest.webmanifest"
    if not p.exists():
        raise HTTPException(status_code=404, detail="manifest 尚未构建")
    return FileResponse(str(p), media_type="application/manifest+json")


@router.get("/offline.html")
async def offline():
    p = STATIC_DIR / "offline.html"
    if not p.exists():
        raise HTTPException(status_code=404, detail="offline.html 尚未构建")
    return FileResponse(str(p), media_type="text/html")


@router.get("/{full_path:path}")
async def spa_fallback(full_path: str):
    if full_path == "favicon.ico":
        return Response(status_code=204)
    first = full_path.split("/", 1)[0]
    if first in _EXCLUDE_FIRST:
        raise HTTPException(status_code=404, detail="not found")
    # 已存在的静态文件（如 /icons/x.png）优先；否则回退 SPA 入口
    candidate = STATIC_DIR / full_path
    try:
        if candidate.is_file() and STATIC_DIR in candidate.resolve().parents:
            return FileResponse(str(candidate))
    except OSError:
        pass
    return _index_response()
