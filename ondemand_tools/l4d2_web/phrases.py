# -*- coding: utf-8 -*-
"""翻译词条维护（追加缺失词条 / 管理员主动修改战役名）并同步到 ondemand_maps.cfg。

规则：
1. 新战役入库或重建索引时，检查 `translations/missions.phrases.txt` 与
   `translations/chi/missions.phrases.txt` 是否已有该 mission 键（不区分大小写）。
   若已存在则原封不动保留；若不存在，仅在文件最后一个 `}` 之前追加默认词条。
2. 管理员通过前端主动修改战役名称时，原地更新 `translations/chi/missions.phrases.txt`
   中对应键的 `"chi"` 译名（若不存在则安全追加），绝不改动其他无关行与 BOM 头，
   并同步刷新 `configs/ondemand_maps.cfg`。
"""

from __future__ import annotations

import re
from pathlib import Path

from .oplog import OpLog

_sync = None


def bind_sync_module(sync_mod) -> None:
    global _sync
    _sync = sync_mod


def _sync_mod():
    if _sync is None:  # pragma: no cover
        raise RuntimeError("phrases.bind_sync_module() 未被调用")
    return _sync


def _sanitize_phrase_value(value: str) -> str:
    return str(value or "").replace('"', "'").replace("\r", " ").replace("\n", " ").strip()


def ensure_phrases_entries(phrases_path: Path, lang_code: str, entries: dict[str, str]) -> list[str]:
    """仅在文件末尾 '}' 前追加缺失的键，返回新增键列表；原有内容逐字节保留。"""
    if not entries:
        return []
    sync = _sync_mod()
    phrases_path = Path(phrases_path)
    phrases_path.parent.mkdir(parents=True, exist_ok=True)
    if not phrases_path.is_file():
        phrases_path.write_text('"Phrases"\n{\n}\n', encoding="utf-8")

    raw_bytes = phrases_path.read_bytes()
    has_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    text = sync.decode_text_bytes(raw_bytes)
    newline = "\r\n" if "\r\n" in text else "\n"

    existing_lower: set[str] = set()
    try:
        root = sync.parse_kv(text)
        for _, body in root:
            if isinstance(body, list):
                for k, _ in body:
                    existing_lower.add(str(k).strip().lower())
                break
    except Exception:
        for m in re.finditer(r'^\s*"([^"]+)"\s*(?:\{|$)', text, re.M):
            existing_lower.add(m.group(1).strip().lower())

    added_keys: list[str] = []
    blocks: list[str] = []
    for key, display in entries.items():
        clean_key = str(key or "").strip()
        if not clean_key or clean_key.lower() in existing_lower:
            continue
        existing_lower.add(clean_key.lower())
        safe = _sanitize_phrase_value(display) or clean_key
        blocks.append(f'\t"{clean_key}"{newline}\t{{{newline}\t\t"{lang_code}"\t\t"{safe}"{newline}\t}}')
        added_keys.append(clean_key)

    if not blocks:
        return []

    last_brace = text.rfind("}")
    insertion = newline + newline.join(blocks) + newline
    if last_brace != -1:
        prefix = text[:last_brace].rstrip("\r\n")
        new_text = prefix + insertion + "}" + newline
    else:
        new_text = f'"Phrases"{newline}{{' + insertion + "}" + newline

    phrases_path.write_bytes(new_text.encode("utf-8-sig" if has_bom else "utf-8"))
    return added_keys


def upsert_phrase_entry(phrases_path: Path, lang_code: str, key: str, new_display: str) -> tuple[bool, str]:
    """原地更新（或追加）单个词条，保持其他行、注释与 UTF-8 BOM 原样不变。

    返回 ``(是否成功写入, 修改前的旧值)``。
    """
    clean_key = str(key or "").strip()
    safe_val = _sanitize_phrase_value(new_display)
    if not clean_key or not safe_val:
        return False, ""

    sync = _sync_mod()
    phrases_path = Path(phrases_path)
    phrases_path.parent.mkdir(parents=True, exist_ok=True)
    if not phrases_path.is_file():
        phrases_path.write_text('"Phrases"\n{\n}\n', encoding="utf-8")

    raw_bytes = phrases_path.read_bytes()
    has_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    text = sync.decode_text_bytes(raw_bytes)
    newline = "\r\n" if "\r\n" in text else "\n"

    key_pat = re.compile(
        r'(^[ \t]*"' + re.escape(clean_key) + r'"[ \t]*(?:\r?\n)?[ \t]*\{)(.*?)(\})',
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    lang_pat = re.compile(
        r'([ \t]*"' + re.escape(lang_code) + r'"[ \t]+)"([^"]*)"',
        re.IGNORECASE,
    )

    old_value = ""
    matched_any = False

    def _replace_block(m: re.Match) -> str:
        nonlocal old_value, matched_any
        matched_any = True
        head, body, tail = m.group(1), m.group(2), m.group(3)
        lang_m = lang_pat.search(body)
        if lang_m:
            old_value = lang_m.group(2)
            new_body = lang_pat.sub(lambda lm: f'{lm.group(1)}"{safe_val}"', body, count=1)
        else:
            body_clean = body.rstrip("\r\n")
            new_body = f'{body_clean}{newline}\t\t"{lang_code}"\t\t"{safe_val}"{newline}\t'
        return head + new_body + tail

    new_text = key_pat.sub(_replace_block, text)
    if matched_any:
        phrases_path.write_bytes(new_text.encode("utf-8-sig" if has_bom else "utf-8"))
        return True, old_value

    added = ensure_phrases_entries(phrases_path, lang_code, {clean_key: safe_val})
    return bool(added), ""


def apply_translations_to_ondemand_cfg(srv_dir: Path | None, translations) -> bool:
    """将 translations 索引中的最新译名同步写入 configs/ondemand_maps.cfg 的 display 字段。"""
    if not srv_dir or translations is None:
        return False
    cfg_path = Path(srv_dir) / "addons" / "sourcemod" / "configs" / "ondemand_maps.cfg"
    if not cfg_path.is_file():
        return False

    raw = cfg_path.read_text(encoding="utf-8", errors="replace")
    lines = raw.splitlines(keepends=True)
    changed = False

    cur_camp_key = ""
    cur_mission = ""
    cur_disp_idx = -1
    cur_disp_val = ""
    in_chapters = False
    cur_chap_map = ""

    def flush_campaign() -> None:
        nonlocal changed
        if cur_disp_idx >= 0:
            resolved = translations.campaign_name(cur_mission or cur_camp_key, cur_disp_val)
            if resolved and resolved != cur_disp_val:
                safe = resolved.replace('"', "'")
                lines[cur_disp_idx] = re.sub(
                    r'("display"\s+)"[^"]*"',
                    lambda m: f'{m.group(1)}"{safe}"',
                    lines[cur_disp_idx],
                    count=1,
                )
                changed = True

    for idx, line in enumerate(lines):
        stripped = line.strip()
        m_key = re.fullmatch(r'"([^"]+)"', stripped)
        if m_key:
            token = m_key.group(1)
            if token == "OnDemandMaps":
                continue
            if token == "chapters":
                in_chapters = True
                cur_chap_map = ""
                continue
            if not in_chapters:
                flush_campaign()
                cur_camp_key = token
                cur_mission = ""
                cur_disp_idx = -1
                cur_disp_val = ""
            continue

        if stripped == "}" and in_chapters and not cur_chap_map:
            in_chapters = False
            continue
        if stripped == "}" and in_chapters and cur_chap_map:
            cur_chap_map = ""
            continue

        m_kv = re.match(r'^(\s*"([^"]+)"\s+)"([^"]*)"', line)
        if m_kv:
            k_name = m_kv.group(2).lower()
            v_val = m_kv.group(3)
            if not in_chapters:
                if k_name == "mission":
                    cur_mission = v_val
                elif k_name == "display":
                    cur_disp_idx = idx
                    cur_disp_val = v_val
            else:
                if k_name == "map":
                    cur_chap_map = v_val
                elif k_name == "display" and cur_chap_map:
                    ch_res = translations.chapter_name(cur_chap_map, v_val)
                    if ch_res and ch_res != v_val:
                        safe_ch = ch_res.replace('"', "'")
                        lines[idx] = f'{m_kv.group(1)}"{safe_ch}"\n'
                        changed = True

    flush_campaign()
    if changed:
        cfg_path.write_text("".join(lines), encoding="utf-8")
    return changed


def set_campaign_display_name(
    srv_dir: Path | None,
    mission_key: str,
    new_display: str,
    oplog: OpLog | None = None,
    translations=None,
) -> dict:
    """管理员主动修改战役显示名称：同步写入 chi/missions.phrases.txt 并刷新 ondemand_maps.cfg。"""
    if not srv_dir:
        return {"ok": False, "error": "未配置服务端目录"}
    clean_key = str(mission_key or "").strip()
    safe_name = _sanitize_phrase_value(new_display)
    if not clean_key:
        return {"ok": False, "error": "无效的战役标识"}
    if not safe_name:
        return {"ok": False, "error": "战役名称不能为空"}
    if len(safe_name) > 100:
        return {"ok": False, "error": "战役名称过长（请控制在 100 字以内）"}

    trans_dir = Path(srv_dir) / "addons" / "sourcemod" / "translations"
    chi_path = trans_dir / "chi" / "missions.phrases.txt"
    en_path = trans_dir / "missions.phrases.txt"

    ok, old_val = upsert_phrase_entry(chi_path, "chi", clean_key, safe_name)
    if not ok:
        return {"ok": False, "error": "写入 chi/missions.phrases.txt 失败"}

    # SourceMod 加载翻译要求基础 translations/missions.phrases.txt 存在对应键；仅在缺失时补齐，绝不覆盖已有英文名
    ensure_phrases_entries(en_path, "en", {clean_key: safe_name})

    if translations is not None:
        translations.invalidate()
        translations.data()

    cfg_updated = apply_translations_to_ondemand_cfg(srv_dir, translations)
    if oplog:
        old_desc = f"「{old_val}」" if old_val else "（原无中文词条）"
        oplog.record(
            "修改战役名",
            f"战役 {clean_key}：{old_desc} -> 「{safe_name}」（已同步至 chi/missions.phrases.txt）",
        )
    return {
        "ok": True,
        "mission": clean_key,
        "old_display": old_val,
        "new_display": safe_name,
        "cfg_updated": cfg_updated,
    }


def sync_missing_mission_phrases(
    srv_dir: Path | None,
    campaigns: list[dict],
    oplog: OpLog | None = None,
    fallback_names: dict[str, str] | None = None,
    translations=None,
) -> None:
    """检查 missions.phrases.txt 与 chi/missions.phrases.txt，缺失词条则以默认传入名追加。"""
    if not srv_dir:
        return
    trans_dir = Path(srv_dir) / "addons" / "sourcemod" / "translations"
    if not trans_dir.is_dir():
        return

    targets: list[tuple[str, Path]] = []
    if translations is not None and hasattr(translations, "write_targets"):
        targets = translations.write_targets("campaign")
    if not targets:
        targets = [
            ("en", trans_dir / "missions.phrases.txt"),
            ("chi", trans_dir / "chi" / "missions.phrases.txt"),
        ]

    entries: dict[str, str] = {}
    for camp in campaigns or []:
        mission_key = str(camp.get("mission") or camp.get("key") or "").strip()
        if not mission_key:
            continue
        default_title = ""
        if fallback_names:
            default_title = str(fallback_names.get(mission_key.lower()) or "")
        if not default_title:
            default_title = str(camp.get("display") or mission_key).strip()
        entries[mission_key] = default_title

    if not entries:
        return

    any_added = False
    for lang_code, target_path in targets:
        added = ensure_phrases_entries(target_path, lang_code, entries)
        if added:
            any_added = True
            rel_name = f"chi/{target_path.name}" if target_path.parent.name == "chi" else target_path.name
            if oplog:
                oplog.record(
                    "翻译同步",
                    f"已向 {rel_name} 追加 {len(added)} 条默认词条: {', '.join(added[:6])}",
                )

    if any_added and translations is not None:
        translations.invalidate()

    apply_translations_to_ondemand_cfg(srv_dir, translations)
