# -*- coding: utf-8 -*-
"""磁盘容量与冷库概览。

只做 ``statvfs`` + 一次浅层目录累加，全部是同步系统调用，开销可以忽略。
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def dir_size_bytes(path: Path, max_depth: int = 2) -> int:
    total = 0
    path = Path(path)
    if not path.is_dir():
        return 0
    try:
        for entry in os.scandir(path):
            try:
                if entry.is_symlink():
                    continue
                if entry.is_file(follow_symlinks=False):
                    total += entry.stat(follow_symlinks=False).st_size
                elif entry.is_dir(follow_symlinks=False) and max_depth > 0:
                    total += dir_size_bytes(Path(entry.path), max_depth - 1)
            except OSError:
                continue
    except OSError:
        pass
    return total


def count_campaign_dirs(lib: Path | None) -> int:
    if not lib or not Path(lib).is_dir():
        return 0
    try:
        return sum(
            1
            for p in Path(lib).iterdir()
            if p.is_dir() and not p.name.startswith(("_", "."))
        )
    except OSError:
        return 0


def get_disk_status(
    *,
    lib_dir: Path | None,
    srv_dir: Path | None,
    min_free_gb: float,
    auto_ingest_addons: bool,
    cold_mode: bool,
    campaign_count: int,
    pending_count: int,
    pending_names: list[str],
    mounted_key: str,
    mounted_display: str,
    helper_alive: bool,
    helper: dict | None = None,
    cold_cache_bytes: int | None = None,
) -> dict:
    target_path = Path(lib_dir) if (lib_dir and Path(lib_dir).exists()) else (
        Path(srv_dir) if (srv_dir and Path(srv_dir).exists()) else Path("/")
    )
    try:
        lib_usage = shutil.disk_usage(target_path)
    except OSError:
        lib_usage = shutil.disk_usage("/")
    try:
        root_usage = shutil.disk_usage("/")
    except OSError:  # pragma: no cover - 非 Linux 测试环境
        root_usage = lib_usage

    cold_cache_bytes = (
        dir_size_bytes(Path(lib_dir), max_depth=2)
        if cold_cache_bytes is None and lib_dir and Path(lib_dir).is_dir()
        else int(cold_cache_bytes or 0)
    )
    min_free_bytes = int(float(min_free_gb) * (1024 ** 3))

    return {
        "library_path": str(target_path),
        "lib_total": lib_usage.total,
        "lib_used": lib_usage.used,
        "lib_free": lib_usage.free,
        "lib_pct": round((lib_usage.used / lib_usage.total) * 100, 1) if lib_usage.total else 0.0,
        "cold_cache_bytes": cold_cache_bytes,
        "root_total": root_usage.total,
        "root_used": root_usage.used,
        "root_free": root_usage.free,
        "root_pct": round((root_usage.used / root_usage.total) * 100, 1) if root_usage.total else 0.0,
        "min_free_gb": float(min_free_gb),
        "low_space": lib_usage.free <= min_free_bytes,
        "campaign_count": campaign_count,
        "mounted_key": mounted_key,
        "mounted_display": mounted_display,
        "helper_online": bool(helper_alive),
        "helper": dict(helper or {}),
        "cold_mode": bool(cold_mode),
        "auto_ingest_addons": bool(auto_ingest_addons),
        "pending_addons_count": int(pending_count),
        "pending_addons_names": list(pending_names),
    }


def free_bytes(path: Path) -> int:
    try:
        return shutil.disk_usage(Path(path)).free
    except OSError:
        return 0
