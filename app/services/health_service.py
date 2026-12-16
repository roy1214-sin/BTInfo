"""文件健康度与 peer 列表（子任务 ④）。

健康度用 peer 的 piece 位图近似：把真实文件在 file_storage 中的 offset/size
按 piece_length 映射到 piece 区间，统计「完整覆盖该文件所有 piece 的 peer 数」
作为该文件健康度（同时给出最薄弱 piece 的 peer 数）。

核心计算 ``compute_file_coverage`` 为纯函数，便于用合成位图做单元测试；
活跃 swarm 下位图来自 handle.get_peer_info() 的真实 peer_info.pieces。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


def piece_range(offset: int, size: int, piece_length: int) -> tuple[int, int]:
    """返回文件覆盖的 piece 闭区间 [start, end]；空文件返回 (0, -1)。"""
    if size <= 0 or piece_length <= 0:
        return 0, -1
    start = int(offset) // int(piece_length)
    end = (int(offset) + int(size) - 1) // int(piece_length)
    return start, end


def compute_file_coverage(
    files: List[Dict[str, Any]],
    piece_length: int,
    peer_bitmaps: List[List[bool]],
) -> List[Dict[str, Any]]:
    """对每个文件计算健康度。

    peer_bitmaps：若干 peer 的位图（每个为按 piece 索引的 bool 列表）。
    返回列表，元素含 complete_peers / min_piece_peers / pieces 区间 / per_piece。
    """
    result: List[Dict[str, Any]] = []
    for f in files:
        start, end = piece_range(f.get("offset", 0), f.get("size", 0), piece_length)
        if end < start:
            result.append(
                {
                    "index": f.get("index"),
                    "path": f.get("path"),
                    "start_piece": start,
                    "end_piece": end,
                    "complete_peers": 0,
                    "min_piece_peers": 0,
                    "per_piece": [],
                }
            )
            continue
        span = list(range(start, end + 1))
        per_piece = [0] * len(span)
        complete = 0
        for bm in peer_bitmaps:
            covers_all = True
            for k, pi in enumerate(span):
                ok = pi < len(bm) and bool(bm[pi])
                if ok:
                    per_piece[k] += 1
                else:
                    covers_all = False
            if covers_all:
                complete += 1
        result.append(
            {
                "index": f.get("index"),
                "path": f.get("path"),
                "start_piece": start,
                "end_piece": end,
                "complete_peers": complete,
                "min_piece_peers": min(per_piece) if per_piece else 0,
                "per_piece": per_piece,
            }
        )
    return result


def _fmt_ip(ip: Any) -> str:
    try:
        if isinstance(ip, tuple) and len(ip) >= 1:
            addr = ip[0]
            if isinstance(addr, bytes):
                addr = addr.decode("utf-8", "ignore")
            return str(addr)
        return str(ip)
    except Exception:  # noqa: BLE001
        return ""


def peers_from_handle(handle: Any) -> List[Dict[str, Any]]:
    """从 libtorrent handle 读取当前连接 peer 列表（IP / 客户端 / 进度）。"""
    out: List[Dict[str, Any]] = []
    if handle is None:
        return out
    try:
        infos = handle.get_peer_info()
    except Exception:  # noqa: BLE001
        return out
    for p in infos:
        try:
            progress = round(float(p.progress) * 100.0, 2)
        except Exception:  # noqa: BLE001
            progress = 0.0
        try:
            client = p.client
            if isinstance(client, bytes):
                client = client.decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001
            client = ""
        out.append({"ip": _fmt_ip(getattr(p, "ip", "")), "client": str(client), "progress": progress})
    return out


def peer_bitmaps_from_handle(handle: Any) -> List[List[bool]]:
    """取每个 peer 的 piece 位图（bool 列表）。"""
    bitmaps: List[List[bool]] = []
    if handle is None:
        return bitmaps
    try:
        infos = handle.get_peer_info()
    except Exception:  # noqa: BLE001
        return bitmaps
    for p in infos:
        try:
            bitmaps.append([bool(x) for x in p.pieces])
        except Exception:  # noqa: BLE001
            continue
    return bitmaps


def find_handle(session: Any, info_hash: str) -> Optional[Any]:
    if session is None:
        return None
    try:
        for h in session.get_torrents():
            try:
                if str(h.status().info_hash) == info_hash:
                    return h
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        return None
    return None
