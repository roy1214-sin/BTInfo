# BTInfo

私有 BitTorrent 站点（信息 / Tracker 后台），后端基于 FastAPI + 异步 SQLAlchemy + MySQL + libtorrent，前端基于 Vue 3 + Vite。

## 技术栈

- 后端：Python（FastAPI、Uvicorn、SQLAlchemy[asyncio]、asyncmy、libtorrent、APScheduler、httpx、passlib[bcrypt]、cryptography）
- 前端：Vue 3 + Vue Router + Vite（构建产物输出到 `static/`，由后端直接托管）
- 数据库：MySQL 8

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
   uvicorn app.main:app --host 0.0.0.0 --port 8080
   ```
4. 首次访问会进入安装配置向导，按提示完成 MySQL 连接与管理员初始化。

> 配置与运行期数据（`instance/`、`logs/`、`torrents/`）不纳入版本管理。

## 故障排查 / Troubleshooting

### 登录（或任何涉及数据库的操作）报 500 —— `Public key retrieval is not allowed over an insecure connection`

**现象**：页面登录提示 `Internal Server Error`；而 `GET /api/health` 仍返回 `{"status":"ok"}`（该接口不查库，所以掩盖了问题），但一登录/一写库就 500。后端日志栈为：
```
asyncmy.errors.OperationalError: (2061, 'Public key retrieval is not allowed over an insecure connection;
enable TLS (ssl=True), pin server_public_key, or set allow_public_key_retrieval=True')
```

**原因**：MySQL 8 默认账号认证插件为 `caching_sha2_password`。`asyncmy` 在**非 TLS** 连接下做首次全量认证，需要获取服务端 RSA 公钥并做 RSA 加密；默认不允许取公钥、且缺少 `cryptography` 包时无法加密，认证失败 → 500。
> 该问题具有迷惑性：mysqld 运行久了有认证缓存时可能"看起来正常"，**一旦 mysqld 重启（缓存清空）就必现**。

**修复（已内置，推荐）**：
1. `requirements.txt` 已包含 **`cryptography`**（asyncmy 处理 caching_sha2 的 RSA 加密必需依赖）。
2. `app/db.py` 的 `create_async_engine(...)` 已加 `connect_args={"allow_public_key_retrieval": True}`。
3. 数据库账号**保持 MySQL 默认 `caching_sha2_password` 即可，无需降级**。

按上面的「本地运行」`pip install -r requirements.txt` 后重启服务即可。

**备选（不推荐，属降级）**：将库账号改为 `mysql_native_password`：
```sql
ALTER USER '<user>'@'<host>' IDENTIFIED WITH mysql_native_password BY '<password>';
FLUSH PRIVILEGES;
```

**验证**：用正确账号 `POST /auth/login` 返回 `200` 且带 `token`；错误凭据返回 `401`（而不是 `500`）。
