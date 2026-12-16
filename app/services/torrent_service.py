"""种子管理核心服务（子任务 ④）。

磁盘存储约定：用户可见文件名只存数据库，磁盘路径统一使用内部 ID
``torrents/{user_id}/{internal_id}.torrent``；上传原始字节另存一份
``{internal_id}.orig.torrent`` 作为「一键舍弃」回退基线。

重建约束：文件树改名/排序属于 info 字典元数据改动，piece 内容未变。这里采取
「直接编辑 info 字典并逐字节保留 piece hashes」的方式：改写 ``info['files']`` 的
路径/顺序（必要时按文件对齐的 piece 段同步重排 pieces），info 字典变了 →
infohash 变化。**绝不使用 ``create_torrent(torrent_info)`` 重载**（它逐字复制 info，
对文件树/piece 的修改不生效）。仅修改 tracker 时不触碰 info，直接编辑顶层
announce / announce-list，保证 info 字节完全不变、infohash 不变。
"""

from __future__ import annotations

import uuid
import warnings
from pathlib import Path
from typing import Any, Dict, List, Optional

import libtorrent as lt

warnings.filterwarnings("ignore", category=DeprecationWarning)

BASE_DIR = Path(__file__).resolve().parents[2]
TORRENTS_DIR = BASE_DIR / "torrents"
TORRENTS_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------- 路径与加载
def user_dir(user_id: int) -> Path:
    p = TORRENTS_DIR / str(user_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def work_path(user_id: int, internal_id: str) -> Path:
    return user_dir(user_id) / f"{internal_id}.torrent"


def orig_path(user_id: int, internal_id: str) -> Path:
    return user_dir(user_id) / f"{internal_id}.orig.torrent"


def new_internal_id() -> str:
    return uuid.uuid4().hex


def load_torrent_info(data: bytes) -> "lt.torrent_info":
    return lt.torrent_info(data)


# ---------------------------------------------------------------- 元数据读取
def read_files(ti: "lt.torrent_info") -> List[Dict[str, Any]]:
    """返回真实文件列表（排除 .pad 填充文件），路径为根目录相对路径。

    info['files'] 中的 path 不含根 name 段；为保持一致（避免编辑时重复叠加根名），
    这里把 ``file_storage.file_path`` 的根 name 前缀剥离。
    """
    fs = ti.files()
    name = ti.name() or ""
    prefix = f"{name}/" if name else ""
    out: List[Dict[str, Any]] = []
    for i in range(fs.num_files()):
        entry = fs.at(i)
        if getattr(entry, "pad_file", False):
            continue
        full = fs.file_path(i)
        rel = full[len(prefix):] if prefix and full.startswith(prefix) else full
        out.append(
            {
                "index": len(out),
                "path": rel,
                "size": int(fs.file_size(i)),
                "offset": int(fs.file_offset(i)),
            }
        )
    return out


def read_trackers(ti: "lt.torrent_info") -> List[str]:
    seen: List[str] = []
    for t in ti.trackers():
        if t.url and t.url not in seen:
            seen.append(t.url)
    return seen


def torrent_summary(data: bytes) -> Dict[str, Any]:
    ti = load_torrent_info(data)
    files = read_files(ti)
    return {
        "info_hash": str(ti.info_hash()),
        "name": ti.name(),
        "piece_length": int(ti.piece_length()),
        "num_pieces": int(ti.num_pieces()),
        "size_bytes": sum(f["size"] for f in files),
        "files": files,
        "trackers": read_trackers(ti),
    }


# ---------------------------------------------------------------- info 字典编辑
def _path_parts(path: str) -> List[bytes]:
    return [p.encode("utf-8") for p in path.replace("\\", "/").split("/") if p != ""]


def _is_pad_entry(e: dict) -> bool:
    path = e.get(b"path") or []
    return e.get(b"attr") == b"p" or (bool(path) and path[0] == b".pad")


def _group_files(info: dict) -> List[tuple]:
    """把 info['files'] 按「真实文件 + 其后的 .pad 填充」分组。"""
    files = info.get(b"files") or []
    groups: List[tuple] = []
    i = 0
    while i < len(files):
        e = files[i]
        if _is_pad_entry(e):
            i += 1
            continue
        pad = None
        if i + 1 < len(files) and _is_pad_entry(files[i + 1]):
            pad = files[i + 1]
        groups.append((e, pad))
        i += 1 + (1 if pad is not None else 0)
    return groups


def _build_edited(
    data: bytes,
    real: List[Dict[str, Any]],
    overrides: Dict[int, str],
    seq: List[int],
    trackers: List[str],
    piece_length: int,
) -> bytes:
    """直接编辑 info 字典实现文件改名/排序，逐字节保留 piece hashes。"""
    dec = lt.bdecode(data)
    info = dec[b"info"]
    # 转 v1-only：移除 v2 元数据，避免与改名后的 v1 文件列表不一致
    info.pop(b"file tree", None)
    info.pop(b"meta version", None)
    dec.pop(b"piece layers", None)

    plen = max(1, int(piece_length))
    identity = seq == list(range(len(real)))

    if b"files" in info:
        groups = _group_files(info)
        if len(groups) != len(real):
            groups = [(e, None) for e in (info.get(b"files") or [])]

        if identity:
            newfiles = []
            for pos, (e, pad) in enumerate(groups):
                ne = dict(e)
                if pos in overrides:
                    ne[b"path"] = _path_parts(overrides[pos])
                newfiles.append(ne)
                if pad is not None:
                    newfiles.append(dict(pad))
            info[b"files"] = newfiles
            # identity：pieces 保持不变，仅改路径
        else:
            pieces = info.get(b"pieces", b"")
            npieces = len(pieces) // 20
            segs: List[bytes] = []
            cur = 0
            for e, _pad in groups:
                length = int(e.get(b"length", 0))
                pc = (length + plen - 1) // plen
                segs.append(pieces[cur * 20:(cur + pc) * 20])
                cur += pc
            if cur != npieces:
                raise ValueError("该种子文件非按 piece 对齐，暂不支持重排文件顺序")

            newfiles = []
            newpieces = b""
            for pos in seq:
                e, pad = groups[pos]
                ne = dict(e)
                if pos in overrides:
                    ne[b"path"] = _path_parts(overrides[pos])
                newfiles.append(ne)
                if pad is not None:
                    newfiles.append(dict(pad))
                newpieces += segs[pos]
            info[b"files"] = newfiles
            info[b"pieces"] = newpieces
    else:
        # 单文件种子：改名即改 name
        if 0 in overrides:
            info[b"name"] = overrides[0].encode("utf-8")

    dec.pop(b"announce", None)
    dec.pop(b"announce-list", None)
    if trackers:
        dec[b"announce"] = trackers[0].encode("utf-8")
        if len(trackers) > 1:
            dec[b"announce-list"] = [[t.encode("utf-8")] for t in trackers]

    out = lt.bencode(dec)
    load_torrent_info(out)  # 自检可加载
    return out


def rewrite_trackers(data: bytes, trackers: List[str]) -> bytes:
    """仅替换顶层 tracker（announce / announce-list），info 字典逐字节保持不变。"""
    dec = lt.bdecode(data)
    dec.pop(b"announce", None)
    dec.pop(b"announce-list", None)
    clean = [t.strip() for t in trackers if t and t.strip()]
    if clean:
        dec[b"announce"] = clean[0].encode("utf-8")
        if len(clean) > 1:
            dec[b"announce-list"] = [[t.encode("utf-8")] for t in clean]
    return lt.bencode(dec)


def _info_bencode(data: bytes) -> bytes:
    return lt.bencode(lt.bdecode(data)[b"info"])


def info_sha1(data: bytes) -> str:
    import hashlib

    return hashlib.sha1(_info_bencode(data)).hexdigest()


# ---------------------------------------------------------------- 保存计划
def _plan(data: bytes, payload: Dict[str, Any]) -> Dict[str, Any]:
    ti = load_torrent_info(data)
    real = read_files(ti)

    overrides: Dict[int, str] = {}
    for item in payload.get("files") or []:
        try:
            idx = int(item.get("index"))
        except (TypeError, ValueError):
            continue
        path = item.get("path")
        if path:
            overrides[idx] = str(path)

    order = payload.get("order")
    seq = [int(x) for x in order] if order else list(range(len(real)))
    if sorted(seq) != list(range(len(real))):
        raise ValueError("order 必须是真实文件索引的一个排列")

    new_paths = [overrides.get(pos, real[pos]["path"]) for pos in seq]
    orig_paths = [real[i]["path"] for i in range(len(real))]
    info_changed = new_paths != orig_paths

    plen_param = payload.get("piece_length")
    plen_changed = False
    if plen_param:
        try:
            plen_changed = int(plen_param) != int(ti.piece_length())
        except (TypeError, ValueError):
            plen_changed = True
    if plen_changed:
        info_changed = True

    trackers = payload.get("trackers")
    if trackers is None:
        trackers = read_trackers(ti)
    else:
        trackers = [str(t).strip() for t in trackers if str(t).strip()]

    return {
        "ti": ti,
        "real": real,
        "overrides": overrides,
        "seq": seq,
        "info_changed": info_changed,
        "plen_changed": plen_changed,
        "trackers": trackers,
    }


def preview_info_change(data: bytes, payload: Dict[str, Any]) -> Dict[str, Any]:
    plan = _plan(data, payload)
    ti = plan["ti"]
    old_ih = str(ti.info_hash())
    if not plan["info_changed"]:
        return {"changed": False, "info_changed": False, "old_infohash": old_ih, "new_infohash": old_ih}
    if plan["plen_changed"]:
        return {
            "changed": True,
            "info_changed": True,
            "piece_length_change_unsupported": True,
            "old_infohash": old_ih,
            "new_infohash": None,
        }
    new_data = _build_edited(
        data, plan["real"], plan["overrides"], plan["seq"], plan["trackers"], int(ti.piece_length())
    )
    new_ih = str(load_torrent_info(new_data).info_hash())
    return {"changed": new_ih != old_ih, "info_changed": True, "old_infohash": old_ih, "new_infohash": new_ih}


def perform_save(data: bytes, payload: Dict[str, Any], orig_data: Optional[bytes] = None) -> Dict[str, Any]:
    """执行保存，返回结果与实际落盘字节。

    - discard_info_changes=True：以 orig_data 为 info 基线还原（info 层改动全部舍弃），
      仅保留请求中的 tracker 改动，infohash 回到原始值。
    - 否则应用 info 改动（如有）与 tracker 改动。
    """
    plan = _plan(data, payload)
    ti = plan["ti"]
    old_ih = str(ti.info_hash())
    discard = bool(payload.get("discard_info_changes", False))

    if discard:
        base = orig_data if orig_data is not None else data
        new_data = rewrite_trackers(base, plan["trackers"])
        nti = load_torrent_info(new_data)
        return {
            "changed": False,
            "discarded": True,
            "old_infohash": old_ih,
            "new_infohash": str(nti.info_hash()),
            "info_hash": str(nti.info_hash()),
            "files": read_files(nti),
            "trackers": read_trackers(nti),
            "data": new_data,
        }

    if plan["info_changed"]:
        if plan["plen_changed"]:
            raise ValueError("修改 piece 长度需要磁盘内容重新计算，本任务不支持（仅支持改名/排序）")
        new_data = _build_edited(
            data, plan["real"], plan["overrides"], plan["seq"], plan["trackers"], int(ti.piece_length())
        )
        nti = load_torrent_info(new_data)
        new_ih = str(nti.info_hash())
        return {
            "changed": new_ih != old_ih,
            "discarded": False,
            "old_infohash": old_ih,
            "new_infohash": new_ih,
            "info_hash": new_ih,
            "files": read_files(nti),
            "trackers": read_trackers(nti),
            "data": new_data,
        }

    cur_trackers = read_trackers(ti)
    if plan["trackers"] != cur_trackers:
        new_data = rewrite_trackers(data, plan["trackers"])
        nti = load_torrent_info(new_data)
        return {
            "changed": False,
            "discarded": False,
            "tracker_changed": True,
            "old_infohash": old_ih,
            "new_infohash": old_ih,
            "info_hash": old_ih,
            "files": read_files(nti),
            "trackers": read_trackers(nti),
            "data": new_data,
        }

    return {
        "changed": False,
        "discarded": False,
        "tracker_changed": False,
        "old_infohash": old_ih,
        "new_infohash": old_ih,
        "info_hash": old_ih,
        "files": read_files(ti),
        "trackers": cur_trackers,
        "data": data,
    }
