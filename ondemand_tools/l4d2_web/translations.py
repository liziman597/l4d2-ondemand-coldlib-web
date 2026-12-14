# -*- coding: utf-8 -*-
"""SourceMod 翻译文件索引（运行时热读取）。

优先级规则（从高到低）：
  1. translations/chi/missions.phrases.txt 与 translations/missions.phrases.txt（用户手动维护与自动补全的主文件）
  2. translations/chi/missions_name.phrases.txt 与 translations/missions_name.phrases.txt（兼容旧命名）
  3. translations/chi/missions_displaytitle.phrases.txt 与 translations/missions_displaytitle.phrases.txt

章节名同理：chi/maps.phrases.txt -> maps.phrases.txt -> maps_map.phrases.txt -> maps_displayname.phrases.txt。
同一逻辑分组内，chi/ 子目录（简体中文）始终优先于根目录（英文）。
"""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from .config import load_json_dict  # noqa: F401

CAMPAIGN_FILES: tuple[tuple[str, str], ...] = (
    ("missions", "missions.phrases.txt"),
    ("missions_name", "missions_name.phrases.txt"),
    ("missions_displaytitle", "missions_displaytitle.phrases.txt"),
)

CHAPTER_FILES: tuple[tuple[str, str], ...] = (
    ("maps", "maps.phrases.txt"),
    ("maps_map", "maps_map.phrases.txt"),
    ("maps_displayname", "maps_displayname.phrases.txt"),
)

ALL_GROUPS: tuple[tuple[str, str], ...] = CAMPAIGN_FILES + CHAPTER_FILES

_sync = None


def bind_sync_module(sync_mod) -> None:
    global _sync
    _sync = sync_mod


def _sync_mod():
    if _sync is None:  # pragma: no cover
        raise RuntimeError("translations.bind_sync_module() 未被调用")
    return _sync


class TranslationIndex:
    def __init__(self, srv_dir: Path | None) -> None:
        self.srv = Path(srv_dir) if srv_dir else None
        self._lock = threading.Lock()
        self._signature: tuple | None = None
        self._data: dict[str, dict[str, str]] = {}
        self._files: list[dict] = []

    @property
    def base_dir(self) -> Path | None:
        if not self.srv:
            return None
        return self.srv / "addons" / "sourcemod" / "translations"

    def _candidates(self) -> list[tuple[str, Path]]:
        base = self.base_dir
        if not base:
            return []
        found: list[tuple[str, Path]] = []
        for logical, name in ALL_GROUPS:
            # chi/ 简体中文优先于根目录英文，防止 missions.phrases.txt 的英文覆盖 chi/ 中文
            found.append((logical, base / "chi" / name))
            found.append((logical, base / name))
        return found

    def _compute_signature(self) -> tuple:
        parts: list[tuple] = []
        for logical, path in self._candidates():
            try:
                st = path.stat()
                parts.append((logical, str(path), st.st_mtime_ns, st.st_size))
            except OSError:
                parts.append((logical, str(path), 0, 0))
        return tuple(parts)

    def signature(self) -> tuple:
        return self._compute_signature()

    def invalidate(self) -> None:
        with self._lock:
            self._signature = None

    def data(self) -> dict[str, dict[str, str]]:
        signature = self._compute_signature()
        if signature == self._signature:
            return self._data
        with self._lock:
            if signature == self._signature:
                return self._data
            self._load(signature)
            return self._data

    def _load(self, signature: tuple) -> None:
        sync = _sync_mod()
        data: dict[str, dict[str, str]] = {logical: {} for logical, _ in ALL_GROUPS}
        files: list[dict] = []
        for logical, path in self._candidates():
            entry = {
                "name": path.name,
                "path": str(path),
                "exists": path.is_file(),
                "mtime_str": "-",
                "entries": 0,
                "logical": logical,
            }
            if path.is_file():
                try:
                    entry["mtime_str"] = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                except OSError:
                    pass
                try:
                    loaded = sync.load_sm_phrases(path)
                except Exception:
                    loaded = {}
                # 先出现的优先：chi/ 优先于根目录
                for key, value in loaded.items():
                    key_l = str(key).strip().lower()
                    if key_l and key_l not in data[logical]:
                        data[logical][key_l] = str(value).strip()
                entry["entries"] = len(loaded)
            files.append(entry)
        self._data = data
        self._files = files
        self._signature = signature

    def campaign_name(self, mission_name: str, config_display: str = "") -> str:
        data = self.data()
        for key in (
            str(mission_name or "").strip().lower(),
            str(config_display or "").strip().lower(),
        ):
            if not key:
                continue
            for logical, _ in CAMPAIGN_FILES:
                value = data.get(logical, {}).get(key)
                if value:
                    return value
        return ""

    def chapter_name(self, map_stem: str, config_display: str = "") -> str:
        data = self.data()
        for key in (
            str(map_stem or "").strip().lower(),
            str(config_display or "").strip().lower(),
        ):
            if not key:
                continue
            for logical, _ in CHAPTER_FILES:
                value = data.get(logical, {}).get(key)
                if value:
                    return value
        return ""

    def stats(self) -> dict:
        self.data()
        total = {logical: len(entries) for logical, entries in self._data.items()}
        existing = [f for f in self._files if f["exists"]]
        return {
            "base_dir": str(self.base_dir) if self.base_dir else "",
            "files": list(self._files),
            "counts": total,
            "existing_count": len(existing),
            "total_entries": sum(f["entries"] for f in existing),
        }

    def write_targets(self, kind: str = "campaign") -> list[tuple[str, Path]]:
        """返回自动补全词条的目标文件列表 (lang_code, Path)。"""
        base = self.base_dir
        if not base:
            return []
        if kind == "chapter":
            return [
                ("en", base / "maps.phrases.txt"),
                ("chi", base / "chi" / "maps.phrases.txt"),
            ]
        return [
            ("en", base / "missions.phrases.txt"),
            ("chi", base / "chi" / "missions.phrases.txt"),
        ]
