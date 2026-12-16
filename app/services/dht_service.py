"""DHT 配置管理：分层字段定义、默认值、持久化与对 libtorrent 会话生效。"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import ApiError
from . import settings_service

LAYER_BASIC = "basic"
LAYER_ADVANCED = "advanced"


def _f(name: str, label: str, default: Any, vtype: str, layer: str, desc: str) -> dict:
    return {
        "name": name,
        "label": label,
        "default": default,
        "type": vtype,
        "layer": layer,
        "description": desc,
    }


# 字段定义（名称即 libtorrent 设置名）
FIELDS: List[dict] = [
    # 第一层（默认展开）
    _f("dht_privacy_lookups", "隐私查询", True, "bool", LAYER_BASIC, "DHT 隐私查询开关（本系统默认开启 true）"),
    _f("dht_max_peers_reply", "最大 peers 响应", 100, "int", LAYER_BASIC, "DHT 单次响应返回的最大 peer 数"),
    _f("dht_search_branching", "搜索分支", 5, "int", LAYER_BASIC, "DHT 查找的并发分支数"),
    _f("dht_max_fail_count", "最大失败次数", 20, "int", LAYER_BASIC, "DHT 节点最大失败计数"),
    _f("dht_announce_interval", "announce 间隔(秒)", 900, "int", LAYER_BASIC, "DHT announce 间隔"),
    # 第二层（默认折叠）
    _f("dht_max_torrents", "最大 torrents", 2000, "int", LAYER_ADVANCED, "DHT 跟踪的最大 torrent 数"),
    _f("dht_max_dht_items", "最大 DHT 条目", 700, "int", LAYER_ADVANCED, "DHT 保存的最大条目数"),
    _f("dht_max_peers", "最大 peers", 500, "int", LAYER_ADVANCED, "DHT 跟踪的最大 peer 数"),
    _f("dht_max_torrent_search_reply", "最大搜索响应", 20, "int", LAYER_ADVANCED, "torrent 搜索响应上限"),
    _f("dht_block_timeout", "封锁超时(秒)", 300, "int", LAYER_ADVANCED, "节点封锁时长"),
    _f("dht_block_ratelimit", "封锁速率", 5, "int", LAYER_ADVANCED, "节点封锁速率限制"),
    _f("dht_item_lifetime", "条目生命周期", 0, "int", LAYER_ADVANCED, "DHT 条目生命周期(0 表示默认)"),
    _f("dht_sample_infohashes_interval", "采样 infohashes 间隔(秒)", 21600, "int", LAYER_ADVANCED, "采样 infohashes 的间隔"),
    _f("dht_max_infohashes_sample_count", "最大采样数", 20, "int", LAYER_ADVANCED, "单次采样 infohashes 最大数量"),
    _f("dht_upload_rate_limit", "上传速率限制(B/s)", 8000, "int", LAYER_ADVANCED, "上传速率上限"),
]

FIELD_MAP: Dict[str, dict] = {f["name"]: f for f in FIELDS}
FIELD_DEFAULTS: Dict[str, Any] = {f["name"]: f["default"] for f in FIELDS}


def _coerce(field: dict, value: Any) -> Any:
    if field["type"] == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    # int
    try:
        ivalue = int(value)
    except (TypeError, ValueError):
        raise ApiError(f"字段 {field['name']} 需为整数", status_code=400, field=field["name"])
    if ivalue < 0:
        raise ApiError(f"字段 {field['name']} 不能为负数", status_code=400, field=field["name"])
    return ivalue


async def get_effective(session: AsyncSession) -> Dict[str, Any]:
    saved = await settings_service.get_setting(session, settings_service.DHT_CONFIG) or {}
    effective = dict(FIELD_DEFAULTS)
    for k, v in saved.items():
        if k in FIELD_MAP:
            effective[k] = v
    return effective


def build_lt_settings(effective: Dict[str, Any]) -> Dict[str, Any]:
    return {name: effective.get(name, FIELD_DEFAULTS[name]) for name in FIELD_MAP}


def _layer_fields(effective: Dict[str, Any], layer: str) -> List[dict]:
    out = []
    for f in FIELDS:
        if f["layer"] != layer:
            continue
        out.append({
            "name": f["name"],
            "label": f["label"],
            "description": f["description"],
            "type": f["type"],
            "default": f["default"],
            "value": effective.get(f["name"], f["default"]),
        })
    return out


def schema_response(effective: Dict[str, Any]) -> dict:
    """返回分层 DHT 配置：第一层默认展开、第二层默认折叠，均含默认值。"""
    return {
        "groups": [
            {
                "key": LAYER_BASIC,
                "title": "第一层（基础配置）",
                "expanded": True,
                "fields": _layer_fields(effective, LAYER_BASIC),
            },
            {
                "key": LAYER_ADVANCED,
                "title": "第二层（高级配置）",
                "expanded": False,
                "fields": _layer_fields(effective, LAYER_ADVANCED),
            },
        ],
        "values": effective,
    }


def apply_to_session(ses, effective: Dict[str, Any]) -> None:
    if ses is None:
        return
    try:
        ses.apply_settings(build_lt_settings(effective))
    except Exception:  # noqa: BLE001
        pass


async def save_and_apply(session: AsyncSession, updates: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(updates, dict):
        raise ApiError("DHT 配置需为对象", status_code=400)
    effective = await get_effective(session)
    for key, value in updates.items():
        if key not in FIELD_MAP:
            raise ApiError(f"未知 DHT 字段：{key}", status_code=400, field=key)
        effective[key] = _coerce(FIELD_MAP[key], value)
    # 仅持久化与默认不同的覆盖项（保存完整值也可，这里保存完整以确保可重读）
    await settings_service.set_setting(session, settings_service.DHT_CONFIG, effective)

    # 对会话生效：转换会话 + 主 libtorrent 全局会话
    from . import magnet_service, libtorrent_service

    apply_to_session(magnet_service.peek_conversion_session(), effective)
    apply_to_session(libtorrent_service.get_session(), effective)
    return effective
