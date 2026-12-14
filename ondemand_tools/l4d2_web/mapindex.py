# -*- coding: utf-8 -*-
"""地图名 → 战役 / 第几关 / 共几关 的索引。

数据来源（都不需要改插件）：

1. ``addons/sourcemod/configs/ondemand_maps.cfg`` —— 冷库三方图的章节表（含中文译名）；
2. ``left4dead2/missions/*.txt`` —— 官方图与任何以传统方式安装的图；
3. ``translations/missions.phrases.txt`` 与 ``chi/`` 版本 —— mission 键的中文译名。

索引带签名缓存：只有相关文件的修改时间变化时才重建，正常情况每次查询只是几次 stat。
"""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path

from . import coldlib

# 仅当翻译文件里查不到时兜底；官方战役的中文名不进 missions.phrases.txt。
OFFICIAL_CAMPAIGN_NAMES = {
    "c1": "死亡中心",
    "c2": "黑色狂欢节",
    "c3": "沼泽激战",
    "c4": "暴风骤雨",
    "c5": "教区",
    "c6": "消逝",
    "c7": "牺牲",
    "c8": "毫不留情",
    "c9": "短暂时刻",
    "c10": "死亡丧钟",
    "c11": "静寂时分",
    "c12": "血腥收获",
    "c13": "寒流",
    "c14": "最后一刻",
}

_OFFICIAL_MAP_RE = re.compile(r"^(c\d+)m(\d+)", re.I)

_sync = None


def bind_sync_module(sync_mod) -> None:
    global _sync
    _sync = sync_mod


def _sync_mod():
    if _sync is None:  # pragma: no cover
        raise RuntimeError("mapindex.bind_sync_module() 未被调用")
    return _sync


def _normalize_map(name: str) -> str:
    value = str(name or "").strip().lower()
    if value.endswith(".bsp"):
        value = value[:-4]
    if "/" in value or "\\" in value:
        value = re.split(r"[\\/]", value)[-1]
    return value


class MapIndex:
    def __init__(self, srv_dir: Path | None, translations=None) -> None:
        self.srv = Path(srv_dir) if srv_dir else None
        self.translations = translations
        self._by_map: dict[str, dict] = {}
        self._signature: tuple | None = None
        self._last_build = 0.0
        self._lock = threading.Lock()

    # ---- 签名与缓存 --------------------------------------------------
    def _compute_signature(self) -> tuple:
        srv = self.srv
        if not srv:
            return ("",)
        parts: list[object] = [str(srv)]
        for rel in (
            "addons/sourcemod/configs/ondemand_maps.cfg",
        ):
            p = srv / rel
            try:
                parts.append((rel, p.stat().st_mtime_ns, p.stat().st_size))
            except OSError:
                parts.append((rel, 0, 0))
        if self.translations is not None:
            parts.append(("translations", self.translations.signature()))
        else:
            for rel in (
                "addons/sourcemod/translations/missions.phrases.txt",
                "addons/sourcemod/translations/chi/missions.phrases.txt",
            ):
                p = srv / rel
                try:
                    parts.append((rel, p.stat().st_mtime_ns, p.stat().st_size))
                except OSError:
                    parts.append((rel, 0, 0))
        missions_dir = srv / "missions"
        try:
            stamp = sorted((p.name, p.stat().st_mtime_ns) for p in missions_dir.glob("*.txt"))
        except OSError:
            stamp = []
        parts.append(tuple(stamp))
        return tuple(parts)

    def ensure(self) -> None:
        signature = self._compute_signature()
        if signature == self._signature:
            return
        with self._lock:
            if signature == self._signature:
                return
            if time.time() - self._last_build < 2.0 and self._by_map:
                return
            self._rebuild(signature)

    # ---- 构建 --------------------------------------------------------
    def _phrases(self) -> dict[str, str]:
        sync = _sync_mod()
        result: dict[str, str] = {}
        if not self.srv:
            return result
        base = self.srv / "addons" / "sourcemod" / "translations"
        for path in (base / "chi" / "missions.phrases.txt", base / "missions.phrases.txt"):
            if not path.is_file():
                continue
            try:
                for key, value in sync.load_sm_phrases(path).items():
                    result.setdefault(str(key).strip().lower(), str(value))
            except Exception:
                continue
        return result

    def _display_for(self, mission_name: str, raw_title: str, phrases: dict[str, str], map_hint: str = "") -> str:
        if self.translations is not None:
            overlay = self.translations.campaign_name(mission_name, raw_title or "")
            if overlay:
                return overlay
        for candidate in (mission_name, raw_title.lstrip("#") if raw_title else ""):
            key = str(candidate or "").strip().lower()
            if key and key in phrases:
                return phrases[key]
        if raw_title and not str(raw_title).startswith("#"):
            return str(raw_title).strip()
        match = _OFFICIAL_MAP_RE.match(map_hint or "")
        if match:
            return OFFICIAL_CAMPAIGN_NAMES.get(match.group(1).lower(), "")
        return ""

    def _rebuild(self, signature: tuple) -> None:
        sync = _sync_mod()
        by_map: dict[str, dict] = {}
        phrases = self._phrases()

        # 1) 冷库三方图
        for key, meta in coldlib.load_ondemand_cfg(self.srv).items():
            chapters = meta.get("chapters") or []
            display = str(meta.get("display") or key)
            if self.translations is not None:
                overlay = self.translations.campaign_name(
                    str(meta.get("mission") or key), str(meta.get("display") or "")
                )
                if overlay:
                    display = overlay
            for idx, chapter in enumerate(chapters, start=1):
                map_name = _normalize_map(chapter.get("map") or "")
                if not map_name or map_name in by_map:
                    continue
                chap_disp = str(chapter.get("display") or "")
                if self.translations is not None:
                    chap_disp = self.translations.chapter_name(map_name, chap_disp) or chap_disp
                by_map[map_name] = {
                    "campaign_key": key,
                    "campaign": display,
                    "chapter": idx,
                    "total": len(chapters),
                    "chapter_name": chap_disp,
                    "official": False,
                    "source": "cold",
                }

        # 2) missions/*.txt（官方图 / 传统方式安装的图）
        if self.srv:
            missions_dir = self.srv / "missions"
            if missions_dir.is_dir():
                for mission_file in sorted(missions_dir.glob("*.txt")):
                    try:
                        text = sync.decode_text_bytes(mission_file.read_bytes())
                    except OSError:
                        continue
                    try:
                        parsed = sync.parse_mission_text(text, mission_file.name)
                    except Exception:
                        continue
                    if not parsed or not parsed.chapters:
                        continue
                    total = len(parsed.chapters)
                    display = self._display_for(
                        parsed.name, parsed.display_title, phrases, parsed.chapters[0][0]
                    )
                    if not display:
                        display = parsed.name
                    for idx, (map_stem, chap_title) in enumerate(parsed.chapters, start=1):
                        map_key = _normalize_map(map_stem)
                        if not map_key or map_key in by_map:
                            continue
                        chap_disp = str(chap_title or "")
                        if self.translations is not None:
                            chap_disp = self.translations.chapter_name(map_key, chap_disp) or chap_disp
                        by_map[map_key] = {
                            "campaign_key": parsed.name,
                            "campaign": display,
                            "chapter": idx,
                            "total": total,
                            "chapter_name": chap_disp,
                            "official": True,
                            "source": "missions",
                        }

        self._by_map = by_map
        self._signature = signature
        self._last_build = time.time()

    # ---- 查询 --------------------------------------------------------
    def describe(self, map_name: str) -> dict | None:
        self.ensure()
        key = _normalize_map(map_name)
        if not key:
            return None
        hit = self._by_map.get(key)
        if hit is None:
            match = _OFFICIAL_MAP_RE.match(key)
            if match:
                prefix = f"{match.group(1).lower()}m{match.group(2)}"
                for candidate, info in self._by_map.items():
                    if candidate.startswith(prefix):
                        hit = info
                        break
        if hit is None:
            return None
        result = dict(hit)
        result["map"] = key
        return result

    @property
    def size(self) -> int:
        self.ensure()
        return len(self._by_map)
