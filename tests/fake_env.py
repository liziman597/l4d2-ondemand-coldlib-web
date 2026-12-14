# -*- coding: utf-8 -*-
"""测试用的假服务器环境。

在 ``.tmp_tests/env/`` 里拼出一套和线上一致的目录结构：

    env/ondemand_tools/     <- 本仓库 ondemand_tools 的完整拷贝（含上游 vendor 文件）
    env/left4dead2/         <- 假服务端目录
    env/library/            <- 假冷库盘

这样测试跑的是"部署到服务器之后"的真实相对路径关系，而不是源码目录。
仓库自带全部依赖，因此不需要外部 upstream 目录。
"""

from __future__ import annotations

import json
import shutil
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
SOURCE_TOOLS = PROJECT_DIR / "ondemand_tools"
ENV_ROOT = PROJECT_DIR / ".tmp_tests" / "env"

SKIP_DIRS = {"__pycache__", ".tmp_tests"}
SKIP_FILES = {"config.json", ".ui_prefs.json", "web_operations.log"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


# ---------------------------------------------------------------------------
# VPK 构造工具（用于制造"合法/被截断/缺分卷"的文件）
# ---------------------------------------------------------------------------
VPK_SIG = 0x55AA1234


def build_vpk_tree(files: list[tuple[str, str, str, bytes]], archive_index: int = 0x7FFF) -> tuple[bytes, bytes]:
    """返回 (tree, data_region)。

    files: [(ext, dir, name, data)]；archive_index=0x7FFF 表示数据内嵌。
    """
    tree = bytearray()
    data = bytearray()
    by_ext: dict[str, list[tuple[str, str, bytes]]] = {}
    for ext, directory, name, content in files:
        by_ext.setdefault(ext, []).append((directory, name, content))

    for ext, items in by_ext.items():
        tree += ext.encode("utf-8") + b"\x00"
        dirs: dict[str, list[tuple[str, bytes]]] = {}
        for directory, name, content in items:
            dirs.setdefault(directory, []).append((name, content))
        for directory, entries in dirs.items():
            tree += directory.encode("utf-8") + b"\x00"
            for name, content in entries:
                offset = len(data)
                if archive_index == 0x7FFF:
                    data += content
                tree += name.encode("utf-8") + b"\x00"
                tree += struct.pack(
                    "<IHHIIH",
                    zlib.crc32(content) & 0xFFFFFFFF,
                    0,
                    archive_index,
                    offset,
                    len(content),
                    0xFFFF,
                )
            tree += b"\x00"
        tree += b"\x00"
    tree += b"\x00"
    return bytes(tree), bytes(data)


def write_vpk(
    path: Path,
    files: list[tuple[str, str, str, bytes]] | None = None,
    version: int = 1,
    truncate_bytes: int = 0,
) -> Path:
    files = [("bsp", "maps", "c1m1_hotel", b"VBSP" + b"\x00" * 64)] if files is None else files
    tree, data = build_vpk_tree(files)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        if version == 2:
            fh.write(struct.pack("<IIIIIII", VPK_SIG, 2, len(tree), len(data), 0, 0, 0))
        else:
            fh.write(struct.pack("<III", VPK_SIG, 1, len(tree)))
        fh.write(tree)
        fh.write(data)
    if truncate_bytes:
        size = max(0, path.stat().st_size - truncate_bytes)
        with path.open("r+b") as fh:
            fh.truncate(size)
    return path


def write_multipart_vpk(dir_path: Path, part_path: Path, payload: bytes) -> None:
    """构造多分卷 VPK：目录树在 dir_path，数据在 part_path（档案号 0）。"""
    tree, _ = build_vpk_tree(
        [("bsp", "maps", "c2m1_highway", payload)], archive_index=0
    )
    dir_path = Path(dir_path)
    dir_path.parent.mkdir(parents=True, exist_ok=True)
    with dir_path.open("wb") as fh:
        fh.write(struct.pack("<IIIIIII", VPK_SIG, 2, len(tree), 0, 0, 0, 0))
        fh.write(tree)
    Path(part_path).write_bytes(payload)


# ---------------------------------------------------------------------------
# 环境搭建
# ---------------------------------------------------------------------------
@dataclass
class Env:
    root: Path
    tools: Path
    srv: Path
    lib: Path

    @property
    def l4d2(self) -> Path:
        return self.srv

    @property
    def addons(self) -> Path:
        return self.srv / "addons"

    @property
    def manual_cache(self) -> Path:
        return self.lib / "_manual_cache"

    @property
    def quarantine(self) -> Path:
        return self.lib / "_quarantine"


_ENV: Env | None = None


def _copy_tree(src: Path, dst: Path) -> None:
    for item in src.rglob("*"):
        if item.is_dir():
            continue
        target = dst / item.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)


def build_env(force: bool = False) -> Env:
    global _ENV
    if _ENV is not None and not force:
        return _ENV

    if not SOURCE_TOOLS.is_dir():
        raise RuntimeError(f"找不到 ondemand_tools 目录: {SOURCE_TOOLS}")

    if ENV_ROOT.exists():
        shutil.rmtree(ENV_ROOT)
    root = ENV_ROOT
    tools = root / "ondemand_tools"
    tools.mkdir(parents=True)

    # 1) 完整拷贝仓库里的 ondemand_tools（含上游 vendor 文件），跳过运行时产物
    for item in SOURCE_TOOLS.rglob("*"):
        if item.is_dir():
            continue
        if any(part in SKIP_DIRS for part in item.parts):
            continue
        if item.name in SKIP_FILES or item.suffix in SKIP_SUFFIXES:
            continue
        target = tools / item.relative_to(SOURCE_TOOLS)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)

    # 2) 假服务端
    srv = root / "left4dead2"
    (srv / "addons").mkdir(parents=True)
    (srv / "missions").mkdir()
    ipc = srv / "addons" / "sourcemod" / "data" / "ondemand_maps"
    ipc.mkdir(parents=True)
    (srv / "addons" / "sourcemod" / "configs").mkdir(parents=True)
    (srv / "addons" / "sourcemod" / "translations" / "chi").mkdir(parents=True)
    (ipc / "mounted.txt").write_text("", encoding="utf-8")

    # 4) 假冷库
    lib = root / "library"
    for sub in ("_manual_cache", "_workshop_cache", "_empty"):
        (lib / sub).mkdir(parents=True)
    (lib / ".cold_mode_enabled").write_text("1", encoding="utf-8")

    # 5) config.json
    cfg = {
        "left4dead2_dir": str(srv),
        "library_root": str(lib),
        "web_password": "test-pass",
        "min_free_gb": 0.001,
        "auto_ingest_addons": True,
        "ingest_settle_seconds": 60,
        "server_query_host": "127.0.0.1",
        "server_query_port": 27013,
    }
    (tools / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    _ENV = Env(root=root, tools=tools, srv=srv, lib=lib)
    ensure_on_path()
    return _ENV


def ensure_on_path() -> None:
    env = _ENV
    if env is None:
        return
    if str(env.tools) not in sys.path:
        sys.path.insert(0, str(env.tools))


def fresh_subdir(name: str) -> Path:
    """每次测试用独立的冷库/服务端子目录，避免互相污染。"""
    env = build_env()
    target = env.root / "cases" / name
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    return target


def write_ondemand_cfg(env: Env, text: str) -> Path:
    path = env.srv / "addons" / "sourcemod" / "configs" / "ondemand_maps.cfg"
    path.write_text(text, encoding="utf-8")
    return path


def write_mission(env: Env, filename: str, body: str) -> Path:
    path = env.srv / "missions" / filename
    path.write_text(body, encoding="utf-8")
    return path


def write_phrases(env: Env, entries: dict[str, str], lang: str = "chi") -> Path:
    base = env.srv / "addons" / "sourcemod" / "translations"
    rel = Path("missions.phrases.txt") if lang == "en" else Path(lang) / "missions.phrases.txt"
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ['"Phrases"', "{"]
    for key, value in entries.items():
        lines += [f'\t"{key}"', "\t{", f'\t\t"{lang}"\t\t"{value}"', "\t}"]
    lines.append("}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    return path


MISSION_TEMPLATE = """\"mission\"
{{
\t\"name\"\t\t\"{name}\"
\t\"displaytitle\"\t\"{title}\"
\t\"modes\"
\t{{
\t\t\"coop\"
\t\t{{
{chapters}
\t\t}}
\t}}
}}
"""


def mission_body(name: str, title: str, maps: list[tuple[str, str]]) -> str:
    chapters = "\n".join(
        f'\t\t\t"{idx}"\n\t\t\t{{\n\t\t\t\t"map"\t\t"{m}"\n\t\t\t\t"displayname"\t\t"{d}"\n\t\t\t}}'
        for idx, (m, d) in enumerate(maps, start=1)
    )
    return MISSION_TEMPLATE.format(name=name, title=title, chapters=chapters)
