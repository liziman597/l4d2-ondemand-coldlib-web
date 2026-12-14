# -*- coding: utf-8 -*-
"""冷库目录的读取与删除。

冷库布局（都在 100GB 云硬盘上）::

    _cold_library/
      _manual_cache/    手动上传的 VPK
      _workshop_cache/  工坊下载的 VPK
      _empty/           官方图时 workshop 指向的空目录
      <战役key>/        只放指向上面两个 cache 的软链接
"""

from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from .config import load_json_dict
from .oplog import OpLog

# 由 web_server 注入 sync_workshop_maps 模块（它负责 VPK/KV 解析）
_sync = None


def bind_sync_module(sync_mod) -> None:
    global _sync
    _sync = sync_mod


def _sync_mod():
    if _sync is None:  # pragma: no cover
        raise RuntimeError("coldlib.bind_sync_module() 未被调用")
    return _sync


def read_mounted_key(srv: Path | None) -> str:
    if not srv:
        return ""
    mp = Path(srv) / "addons" / "sourcemod" / "data" / "ondemand_maps" / "mounted.txt"
    if mp.is_file():
        try:
            return mp.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""
    return ""


def helper_status(srv: Path | None, window_seconds: int = 15) -> dict:
    """读取挂载守护进程心跳，返回可诊断的明细。

    `junction_helper.py` 每 2 秒写一次 ``heartbeat.txt``（内容 ``<epoch>|<cold_mode>``），
    网页上那个"守护进程"指示灯就是它。离线只代表"心跳文件缺失/过期"，
    常见原因：helper 没启动、helper 被 --follow-srcds 判定 srcds 已退出而自杀、
    或者 helper 与网页指向了不同的 left4dead2 目录。
    """
    import time

    result = {
        "found": False,
        "online": False,
        "age_seconds": -1,
        "raw": "",
        "path": "",
        "cold_mode_flag": None,
        "reason": "",
    }
    if not srv:
        result["reason"] = "未配置服务端目录"
        return result
    ipc = Path(srv) / "addons" / "sourcemod" / "data" / "ondemand_maps"
    hb = ipc / "heartbeat.txt"
    result["path"] = str(hb)
    if not hb.is_file():
        result["reason"] = f"未找到心跳文件：{hb}（守护进程没启动过，或路径不对）"
        return result
    result["found"] = True
    try:
        raw = hb.read_text(encoding="utf-8", errors="replace").strip()
    except OSError as exc:
        result["reason"] = f"心跳文件读取失败：{exc}"
        return result
    result["raw"] = raw
    try:
        ts = int(raw.split("|")[0])
        if "|" in raw:
            result["cold_mode_flag"] = raw.split("|")[1].strip() == "1"
    except (ValueError, IndexError):
        result["reason"] = f"心跳内容无法解析（期望 <时间戳>|<0/1>，实际 {raw[:40]!r}）"
        return result
    age = int(time.time()) - ts
    result["age_seconds"] = age
    result["online"] = age <= window_seconds
    if not result["online"]:
        if age < 0:
            result["reason"] = f"心跳时间在未来（服务器时钟异常？差 {-age} 秒）"
        elif age < 120:
            result["reason"] = f"心跳已过期 {age} 秒（守护进程可能刚退出）"
        else:
            result["reason"] = f"心跳已过期 {age // 60} 分钟（守护进程基本可判定为已停止）"
    return result


def helper_online(srv: Path | None, window_seconds: int = 15) -> bool:
    return bool(helper_status(srv, window_seconds).get("online"))


def load_ondemand_cfg(srv: Path | None) -> dict[str, dict]:
    """读取 ondemand_maps.cfg → {战役key: {display, mission, chapters:[{map, display}]}}。"""
    if not srv:
        return {}
    od_cfg = Path(srv) / "addons" / "sourcemod" / "configs" / "ondemand_maps.cfg"
    if not od_cfg.is_file():
        return {}
    sync = _sync_mod()
    result: dict[str, dict] = {}
    try:
        kv = sync.parse_kv(od_cfg.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return {}
    for _, body in kv:
        if not isinstance(body, list):
            continue
        for camp_key, camp_body in body:
            if not isinstance(camp_body, list):
                continue
            display = str(sync.kv_get_first(camp_body, "display") or camp_key)
            mission = str(sync.kv_get_first(camp_body, "mission") or "")
            chapters: list[dict] = []
            ch_sec = sync.kv_get_first(camp_body, "chapters")
            if isinstance(ch_sec, list):
                for _, ch_body in ch_sec:
                    if not isinstance(ch_body, list):
                        continue
                    map_name = str(sync.kv_get_first(ch_body, "map") or "")
                    map_disp = str(sync.kv_get_first(ch_body, "display") or map_name)
                    if map_name:
                        chapters.append({"map": map_name, "display": map_disp})
            result[str(camp_key)] = {"display": display, "mission": mission, "chapters": chapters}
    return result


def mounted_display_name(srv: Path | None, mounted_key: str, translations=None) -> str:
    if not mounted_key:
        return ""
    meta = load_ondemand_cfg(srv).get(mounted_key, {})
    if not meta:
        return ""
    if translations is not None:
        overlay = translations.campaign_name(meta.get("mission") or mounted_key, meta.get("display") or "")
        if overlay:
            return overlay
    return str(meta.get("display") or "")


def list_cold_campaigns(srv: Path | None, lib: Path | None, translations=None) -> dict:
    if not lib or not Path(lib).is_dir():
        return {"ok": True, "campaigns": [], "mounted_key": "", "mounted_display": "", "total_bytes": 0}

    lib_root = Path(lib)
    cfg_meta = load_ondemand_cfg(srv)
    mounted_key = read_mounted_key(srv)

    def _campaign_display(key: str, meta: dict) -> str:
        """翻译文件优先（可热更新），其次 ondemand_maps.cfg，最后目录 key。"""
        if translations is not None:
            overlay = translations.campaign_name(meta.get("mission") or key, meta.get("display") or "")
            if overlay:
                return overlay
        return str(meta.get("display") or key)

    def _chapters(meta: dict) -> list[dict]:
        chapters = [dict(ch) for ch in (meta.get("chapters") or [])]
        if translations is not None:
            for chapter in chapters:
                overlay = translations.chapter_name(chapter.get("map") or "", chapter.get("display") or "")
                if overlay:
                    chapter["display"] = overlay
                    chapter["translated"] = True
        return chapters

    campaigns: list[dict] = []
    total_bytes = 0
    for d in sorted(lib_root.iterdir(), key=lambda x: x.name.lower()):
        if not d.is_dir() or d.name.startswith(("_", ".")):
            continue
        key = d.name
        meta = cfg_meta.get(key, {})
        vpk_items: list[dict] = []
        camp_bytes = 0
        max_mtime = 0.0
        sources: set[str] = set()
        for entry in sorted(d.iterdir(), key=lambda x: x.name.lower()):
            if entry.suffix.lower() != ".vpk":
                continue
            v_size = 0
            v_mtime = 0.0
            v_mtime_str = "-"
            v_src = "本地"
            try:
                real_p = entry.resolve()
                if real_p.is_file():
                    st = real_p.stat()
                    v_size = st.st_size
                    v_mtime = st.st_mtime
                    if v_mtime > max_mtime:
                        max_mtime = v_mtime
                    v_mtime_str = datetime.fromtimestamp(v_mtime).strftime("%Y-%m-%d %H:%M")
                    if "_workshop_cache" in real_p.parts:
                        v_src = "工坊缓存"
                    elif "_manual_cache" in real_p.parts:
                        v_src = "手动上传"
                    else:
                        v_src = "本地库"
                    sources.add(v_src)
            except OSError:
                pass
            camp_bytes += v_size
            vpk_items.append({
                "name": entry.name,
                "size_bytes": v_size,
                "mtime": v_mtime,
                "mtime_str": v_mtime_str,
                "source": v_src,
            })

        total_bytes += camp_bytes
        chapters = _chapters(meta)
        max_mtime_str = datetime.fromtimestamp(max_mtime).strftime("%Y-%m-%d %H:%M") if max_mtime > 0 else "-"
        campaigns.append({
            "key": key,
            "display": _campaign_display(key, meta),
            "mission": meta.get("mission") or "",
            "chapter_count": len(chapters),
            "first_map": chapters[0]["map"] if chapters else "",
            "chapters": chapters,
            "vpks": vpk_items,
            "vpk_count": len(vpk_items),
            "size_bytes": camp_bytes,
            "max_mtime": max_mtime,
            "max_mtime_str": max_mtime_str,
            "source": "/".join(sorted(sources)) or "本地",
            "is_mounted": bool(mounted_key and mounted_key == key),
        })

    return {
        "ok": True,
        "campaigns": campaigns,
        "mounted_key": mounted_key,
        "mounted_display": _campaign_display(mounted_key, cfg_meta.get(mounted_key, {})) if mounted_key else "",
        "total_bytes": total_bytes,
    }


def _campaign_dir(lib_root: Path, key: str) -> Path | None:
    if key.startswith(("_", ".")) or "/" in key or "\\" in key or ".." in key:
        return None
    camp = (lib_root / key).resolve()
    if camp.parent != lib_root or not camp.is_dir():
        return None
    return camp


def _drop_meta_entries(meta_cache: dict, stem: str) -> bool:
    if stem in meta_cache:
        meta_cache.pop(stem, None)
        return True
    return False


def _unlink_real_file(real_target: Path, lib_root: Path, meta_cache: dict) -> tuple[int, bool]:
    """删除软链接指向的真实文件（仅当它位于冷库根目录之内），返回 (释放字节, meta 是否改动)。"""
    freed = 0
    meta_dirty = False
    if lib_root in real_target.parents and real_target.is_file():
        try:
            freed = real_target.stat().st_size
            real_target.unlink(missing_ok=True)
        except OSError:
            return 0, False
        stem = real_target.stem
        if stem.isdigit():
            for ext in (".jpg", ".png"):
                try:
                    (real_target.parent / f"{stem}{ext}").unlink(missing_ok=True)
                except OSError:
                    pass
            meta_dirty = _drop_meta_entries(meta_cache, stem)
    return freed, meta_dirty


def delete_cold_vpks(
    srv: Path | None,
    lib: Path | None,
    items: list[dict],
    oplog: OpLog,
) -> dict:
    if not lib or not Path(lib).is_dir():
        return {"ok": False, "error": "未配置冷库目录"}
    if not items:
        return {"ok": False, "error": "未指定要删除的分卷"}

    lib_root = Path(lib).resolve()
    mounted_key = read_mounted_key(srv)
    meta_cache_path = lib_root / "_meta_cache.json"
    meta_cache = load_json_dict(meta_cache_path)
    meta_dirty = False

    deleted_parts: list[str] = []
    skipped_mounted: list[str] = []
    freed_bytes = 0

    for item in items:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "").strip()
        vpk_name = str(item.get("vpk") or "").strip()
        if not key or not vpk_name:
            continue
        camp_dir = _campaign_dir(lib_root, key)
        if camp_dir is None:
            continue
        if "/" in vpk_name or "\\" in vpk_name or ".." in vpk_name or not vpk_name.lower().endswith(".vpk"):
            continue
        if mounted_key and key == mounted_key:
            if key not in skipped_mounted:
                skipped_mounted.append(key)
                oplog.record("删除拦截", f"战役「{key}」正在运行中，跳过删除分卷 {vpk_name}")
            continue

        link_path = camp_dir / vpk_name
        if not os.path.lexists(link_path):
            continue

        try:
            part_freed = 0
            is_link = link_path.is_symlink()
            real_target = link_path.resolve() if is_link else link_path
            link_path.unlink(missing_ok=True)

            if is_link and real_target != link_path:
                still_referenced = False
                for other_dir in lib_root.iterdir():
                    if not other_dir.is_dir() or other_dir.name.startswith(("_", ".")):
                        continue
                    for other_entry in other_dir.iterdir():
                        try:
                            if other_entry.is_symlink() and other_entry.resolve() == real_target:
                                still_referenced = True
                                break
                        except OSError:
                            pass
                    if still_referenced:
                        break
                if not still_referenced:
                    part_freed, dirty = _unlink_real_file(real_target, lib_root, meta_cache)
                    meta_dirty = meta_dirty or dirty
            elif real_target.is_file():
                part_freed = real_target.stat().st_size
                real_target.unlink(missing_ok=True)

            freed_bytes += part_freed
            remaining = [p for p in camp_dir.glob("*.vpk") if os.path.lexists(p)]
            if not remaining:
                shutil.rmtree(camp_dir, ignore_errors=True)

            deleted_parts.append(f"{key}/{vpk_name}")
            oplog.record("删除分卷", f"已删除 {key}/{vpk_name}（释放 {part_freed / 1048576.0:.1f} MB）")
        except OSError as exc:
            oplog.record("删除失败", f"分卷 {key}/{vpk_name} 删除异常: {exc}")

    if meta_dirty:
        try:
            meta_cache_path.write_text(json.dumps(meta_cache, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    return {
        "ok": True,
        "deleted_parts": deleted_parts,
        "skipped_mounted": skipped_mounted,
        "freed_bytes": freed_bytes,
    }


def delete_cold_campaigns(
    srv: Path | None,
    lib: Path | None,
    keys: list[str],
    oplog: OpLog,
) -> dict:
    if not lib or not Path(lib).is_dir():
        return {"ok": False, "error": "未配置冷库目录"}

    lib_root = Path(lib).resolve()
    mounted_key = read_mounted_key(srv)
    clean_keys = [str(k).strip() for k in (keys or []) if str(k).strip()]
    if not clean_keys:
        return {"ok": False, "error": "未选择要删除的战役"}

    meta_cache_path = lib_root / "_meta_cache.json"
    meta_cache = load_json_dict(meta_cache_path)
    meta_dirty = False

    deleted: list[str] = []
    skipped_mounted: list[str] = []
    freed_bytes = 0

    for key in clean_keys:
        camp_dir = _campaign_dir(lib_root, key)
        if camp_dir is None:
            continue
        if mounted_key and key == mounted_key:
            skipped_mounted.append(key)
            oplog.record("删除拦截", f"战役「{key}」正在运行中，跳过整张删除")
            continue

        camp_freed = 0
        vpk_names: list[str] = []
        for entry in list(camp_dir.iterdir()):
            try:
                if entry.suffix.lower() == ".vpk":
                    vpk_names.append(entry.name)
                if entry.is_symlink():
                    real_target = entry.resolve()
                    entry.unlink(missing_ok=True)
                    sz, dirty = _unlink_real_file(real_target, lib_root, meta_cache)
                    camp_freed += sz
                    meta_dirty = meta_dirty or dirty
                elif entry.is_file():
                    sz = entry.stat().st_size
                    entry.unlink(missing_ok=True)
                    camp_freed += sz
            except OSError as exc:
                oplog.record("删除失败", f"删除文件异常 ({entry.name}): {exc}")

        shutil.rmtree(camp_dir, ignore_errors=True)
        deleted.append(key)
        freed_bytes += camp_freed
        oplog.record(
            "删除战役",
            f"已彻底删除战役「{key}」（包含 {', '.join(vpk_names) or '无VPK'}，释放 {camp_freed / 1048576.0:.1f} MB）",
        )

    if meta_dirty:
        try:
            meta_cache_path.write_text(json.dumps(meta_cache, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    return {
        "ok": True,
        "deleted": deleted,
        "skipped_mounted": skipped_mounted,
        "freed_bytes": freed_bytes,
    }


_INVALID_VPK_CHARS_RE = re.compile(r'[<>:"/\\|?*\';&$`!()\[\]{}~#%^]')
_PART_SUFFIX_RE = re.compile(r"^(.+?)(_dir|_\d{3})$", re.IGNORECASE)


def validate_vpk_stem(raw_name: str) -> tuple[bool, str, str]:
    """校验并规范化 VPK 主文件名（不含 .vpk 后缀）。

    规则：
    1. 不允许更改为非 .vpk 格式（若用户输入末尾带 .vpk 则自动剥离，带其他扩展名则拒绝）；
    2. .vpk 前的主干名中严禁出现点号 '.'（防止如 v1.3 导致脚本或插件截断扩展名出错）；
    3. 严禁出现路径分隔符、控制字符、Shell/KV 特殊符号及影响地图加载的字符；
    4. 不能以空格或连字符 '-' 开头，长度 1~80 字符。

    返回 ``(是否合法, 规范化后的主文件名, 错误原因)``。
    """
    name = str(raw_name or "").strip()
    if not name:
        return False, "", "文件名不能为空"

    if name.lower().endswith(".vpk"):
        name = name[:-4].strip()
    if not name:
        return False, "", "文件名不能为空"

    for bad_ext in (".zip", ".tgz", ".gz", ".tar", ".rar", ".7z", ".txt", ".cfg", ".smx", ".sp", ".bsp", ".exe"):
        if name.lower().endswith(bad_ext):
            return False, "", f"不允许将 VPK 修改为 {bad_ext} 格式"

    if "." in name:
        return False, "", "在 .vpk 前不能包含点号 '.'（例如版本号 v1.3 请写为 v1_3）"

    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        return False, "", "文件名包含不可见控制字符"

    if _INVALID_VPK_CHARS_RE.search(name):
        return False, "", "文件名包含非法字符（禁止 / \\ : * ? \" < > | ' ; & $ ` ! ( ) [ ] { } ~ # % ^）"

    if name.startswith("-"):
        return False, "", "文件名不能以连字符 '-' 开头"

    if len(name) > 80:
        return False, "", "文件名过长（请控制在 80 个字符以内）"

    return True, name, ""


def rename_cold_vpk(
    srv: Path | None,
    lib: Path | None,
    key: str,
    old_vpk: str,
    new_raw_name: str,
    oplog: OpLog,
) -> dict:
    """安全重命名冷库中的 VPK 文件（同步更新底层真实文件与战役目录软链接）。"""
    if not lib or not Path(lib).is_dir():
        return {"ok": False, "error": "未配置冷库目录"}

    clean_key = str(key or "").strip()
    old_name = str(old_vpk or "").strip()
    if not clean_key or not old_name:
        return {"ok": False, "error": "缺少战役或文件名参数"}

    lib_root = Path(lib).resolve()
    camp_dir = _campaign_dir(lib_root, clean_key)
    if camp_dir is None:
        return {"ok": False, "error": "无效的战役目录"}

    if "/" in old_name or "\\" in old_name or ".." in old_name or not old_name.lower().endswith(".vpk"):
        return {"ok": False, "error": "原文件名不合法"}

    mounted_key = read_mounted_key(srv)
    if mounted_key and clean_key == mounted_key:
        return {"ok": False, "error": f"战役「{clean_key}」当前正在服务器运行中，请先切回官方图后再重命名"}

    ok, clean_stem, err = validate_vpk_stem(new_raw_name)
    if not ok:
        return {"ok": False, "error": err}

    new_name = f"{clean_stem}.vpk"
    if new_name == old_name:
        return {"ok": False, "error": "新文件名与原文件名相同"}

    link_path = camp_dir / old_name
    if not os.path.lexists(link_path):
        return {"ok": False, "error": f"找不到文件：{old_name}"}

    if not link_path.is_symlink():
        return {"ok": False, "error": "该条目不是冷库软链接，无法直接重命名"}

    real_target = link_path.resolve()
    if lib_root not in real_target.parents or not real_target.is_file():
        return {"ok": False, "error": "底层源文件不存在或不在冷库目录内"}

    if "_workshop_cache" in real_target.parts and real_target.stem.isdigit():
        return {
            "ok": False,
            "error": "该文件属于 Steam 工坊订阅缓存（以工坊 ID 命名），修改文件名会导致无法检测工坊更新；如需自定义名称请直接修改左侧「战役名称」。",
        }

    m_old = _PART_SUFFIX_RE.match(Path(old_name).stem)
    if m_old and m_old.group(2).lower() != "_dir":
        base_prefix = m_old.group(1)
        if (real_target.parent / f"{base_prefix}_dir.vpk").is_file():
            return {
                "ok": False,
                "error": f"这是多分卷数据包，请直接重命名主目录文件「{base_prefix}_dir.vpk」，系统会自动同步所有分卷。",
            }

    rename_pairs: list[tuple[Path, Path]] = []
    if m_old and m_old.group(2).lower() == "_dir":
        old_base = m_old.group(1)
        new_base = clean_stem[:-4] if clean_stem.lower().endswith("_dir") else clean_stem
        if not new_base:
            return {"ok": False, "error": "主分卷名称不能为空"}
        new_name = f"{new_base}_dir.vpk"
        if new_name == old_name:
            return {"ok": False, "error": "新文件名与原文件名相同"}
        for sibling in sorted(real_target.parent.glob(f"{old_base}_*.vpk")):
            sm = _PART_SUFFIX_RE.match(sibling.stem)
            if not sm or sm.group(1).lower() != old_base.lower():
                continue
            suf = sm.group(2)
            rename_pairs.append((sibling, real_target.parent / f"{new_base}{suf}.vpk"))
    else:
        rename_pairs.append((real_target, real_target.parent / new_name))

    for src_f, dst_f in rename_pairs:
        if dst_f != src_f and dst_f.exists():
            return {"ok": False, "error": f"目标文件名已存在：{dst_f.name}"}
        dst_link = camp_dir / dst_f.name
        if dst_f.name != src_f.name and os.path.lexists(dst_link):
            return {"ok": False, "error": f"当前战役下已存在同名文件：{dst_f.name}"}

    try:
        for src_f, dst_f in rename_pairs:
            src_f.rename(dst_f)
            old_lnk = camp_dir / src_f.name
            new_lnk = camp_dir / dst_f.name
            if os.path.lexists(old_lnk):
                old_lnk.unlink(missing_ok=True)
            if os.path.lexists(new_lnk):
                new_lnk.unlink(missing_ok=True)
            os.symlink(dst_f, new_lnk)
    except OSError as exc:
        return {"ok": False, "error": f"重命名失败：{exc}"}

    detail_str = (
        f"{old_name} -> {new_name}（含 {len(rename_pairs)} 个分卷）"
        if len(rename_pairs) > 1
        else f"{old_name} -> {new_name}"
    )
    oplog.record("修改VPK名", f"战役「{clean_key}」：{detail_str}")
    return {
        "ok": True,
        "key": clean_key,
        "old_vpk": old_name,
        "new_vpk": new_name,
        "renamed_count": len(rename_pairs),
    }


_SAFE_MAP_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def switch_cold_campaign_map(
    srv: Path | None,
    lib: Path | None,
    key: str,
    map_name: str,
    target_session: str,
    oplog: OpLog,
    translations=None,
) -> dict:
    """通过目标 srcds 会话的插件指令 sm_od_map 挂载冷库战役并执行 changelevel 无感换图。"""
    import time
    from .tasks import send_srcds_command

    if not srv or not Path(srv).is_dir():
        return {"ok": False, "error": "未配置服务端目录"}
    if not lib or not Path(lib).is_dir():
        return {"ok": False, "error": "未配置冷库目录"}

    clean_key = str(key or "").strip()
    if not clean_key:
        return {"ok": False, "error": "缺少战役目录 Key"}

    lib_root = Path(lib).resolve()
    camp_dir = _campaign_dir(lib_root, clean_key)
    if camp_dir is None:
        return {"ok": False, "error": f"冷库中不存在战役目录：{clean_key}"}

    cfg_meta = load_ondemand_cfg(srv)
    meta = cfg_meta.get(clean_key, {})
    chapters = meta.get("chapters") or []

    chosen_map = str(map_name or "").strip()
    if not chosen_map and chapters:
        chosen_map = str(chapters[0].get("map") or "").strip()
    if not chosen_map:
        return {"ok": False, "error": "该战役未解析到可用章节地图代码"}

    if not _SAFE_MAP_RE.match(chosen_map) or ".." in chosen_map or "/" in chosen_map or "\\" in chosen_map:
        return {"ok": False, "error": f"非法的地图代码：{chosen_map}"}

    chap_idx = 0
    chap_title = chosen_map
    for idx, ch in enumerate(chapters, start=1):
        if str(ch.get("map") or "").strip().lower() == chosen_map.lower():
            chosen_map = str(ch.get("map") or chosen_map).strip()
            chap_idx = idx
            chap_title = str(ch.get("display") or chosen_map).strip()
            break
    if chapters and chap_idx == 0:
        return {"ok": False, "error": f"章节 {chosen_map} 不属于战役 {clean_key}"}

    camp_display = mounted_display_name(srv, clean_key, translations) or str(meta.get("display") or clean_key)

    cold_flag = (lib_root / ".cold_mode_enabled").is_file()
    if cold_flag:
        st = helper_status(srv)
        if not st.get("online"):
            return {
                "ok": False,
                "error": f"挂载守护进程（junction_helper）当前离线，无法自动挂载冷库地图！({st.get('reason') or '请先启动 l4d2_helper'})",
            }
        # 由服务端插件 l4d2_ondemand_maps.smx 执行 sm_od_map：
        # 它会自动生成带序号的 IPC 请求让 junction_helper 秒级挂载软链接、刷新引擎 VPK 搜索路径，再执行 changelevel（不踢玩家）
        sent_sessions = send_srcds_command(f"sm_od_map {chosen_map}", target_session=target_session)
        if not sent_sessions:
            return {
                "ok": False,
                "error": f"未找到运行中的目标 screen 会话「{target_session}」，无法发送换图指令",
            }
        deadline = time.monotonic() + 5.0
        mounted_ok = False
        while time.monotonic() < deadline:
            if read_mounted_key(srv) == clean_key:
                mounted_ok = True
                break
            time.sleep(0.1)
        if not mounted_ok:
            return {
                "ok": False,
                "error": f"已向会话 {', '.join(sent_sessions)} 发送 sm_od_map {chosen_map}，但 5 秒内未检测到「{clean_key}」挂载完成，请检查 screen -r {target_session} 输出",
            }
    else:
        sent_sessions = send_srcds_command(f"changelevel {chosen_map}", target_session=target_session)
        if not sent_sessions:
            return {
                "ok": False,
                "error": f"未找到运行中的目标 screen 会话「{target_session}」，无法发送 changelevel 指令",
            }

    chap_desc = f"第 {chap_idx} 章「{chap_title}」({chosen_map})" if chap_idx else chosen_map
    sess_desc = ", ".join(sent_sessions)
    oplog.record(
        "远程换图",
        f"战役「{camp_display}」({clean_key}) -> {chap_desc} [sm_od_map / changelevel | 会话: {sess_desc}]",
    )
    return {
        "ok": True,
        "key": clean_key,
        "campaign_display": camp_display,
        "map": chosen_map,
        "chapter": chap_idx,
        "chapter_display": chap_title,
        "sessions": sent_sessions,
    }
