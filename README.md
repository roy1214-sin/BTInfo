# BTInfo

私有 BitTorrent 站点（信息 / Tracker 后台），后端基于 FastAPI + 异步 SQLAlchemy + MySQL + libtorrent，前端基于 Vue 3 + Vite。

## 技术栈

- 后端：Python（FastAPI、Uvicorn、SQLAlchemy[asyncio]、asyncmy、libtorrent、APScheduler、httpx、passlib[bcrypt]）
- 前端：Vue 3 + Vue Router + Vite（构建产物输出到 `static/`，由后端直接托管）
- 数据库：MySQL

## 目录结构

```
app/            后端源码（routers / services / models / 安装向导）
frontend/       前端源码（Vue3 + Vite）
static/         前端构建产物（后端静态托管）
requirements.txt
```

## 本地运行

1. 安装依赖
   ```bash
   python -m venv .venv && . .venv/bin/activate
   pip install -r requirements.txt
   ```
2. 前端构建（可选，仓库已含构建产物 `static/`）
   ```bash
   cd frontend && npm install && npm run build
   ```
3. 启动后端
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
4. 首次访问会进入安装配置向导，按提示完成 MySQL 连接与管理员初始化。

> 配置与运行期数据（`instance/`、`logs/`、`torrents/`）不纳入版本管理。
