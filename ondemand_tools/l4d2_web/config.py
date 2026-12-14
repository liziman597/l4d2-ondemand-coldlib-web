# -*- coding: utf-8 -*-
"""路径与运行时配置。

所有模块都通过显式传入的 :class:`Paths` 定位资源，不依赖模块级全局常量，
这样测试时可以指向一个临时目录，生产运行时仍指向 ``ondemand_tools/``。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

# 前端脚本按此顺序注入；新增一个功能只需要在 ui/overlay/ 放文件并加进这个清单。
OVERLAY_SCRIPTS: tuple[str, ...] = (
    "00-core.js",
    "10-diskbar.js",
    "20-coldlib.js",
    "25-oplog.js",
    "30-serverinfo.js",
    "35-admin-shell.js",
)

# 游客页面只加载这几个（无管理页、无工坊页、无日志）。
GUEST_SCRIPTS: tuple[str, ...] = (
    "00-core.js",
    "20-coldlib.js",
    "30-serverinfo.js",
    "40-guest-shell.js",
)

DEFAULT_CFG: dict = {
    "min_free_gb": 3.0,
    "auto_ingest_addons": True,
    # 上传完成后文件必须连续静止这么多秒才纳入自动收纳（防残件）。
    "ingest_settle_seconds": 60,
    # 后台扫描间隔（秒）。空目录时只是一次 scandir，几乎零开销。
    "ingest_scan_interval": 8.0,
    # 是否接受 addons/ 下的 .zip / .tar.gz / .tgz 压缩包。
    "ingest_accept_archives": True,
    # 校验失败的文件移入 <冷库>/_quarantine/，不建库。
    "ingest_quarantine_invalid": True,
    # 服务器状态查询（A2S，UDP）。auto = 自动从 /proc/net/udp 读取 srcds 实际绑定地址。
    "server_query_host": "auto",
    "server_query_port": 27013,
    # 目标游戏服 screen 会话名，用于远程换图与重载插件，避免误触其他会话。
    "srcds_screen_session": "l4d2",
}

DEFAULT_UI_CFG: dict = {
    "theme": "light",
    "lang": "zh",
    "log_collapsed": False,
}


@dataclass(frozen=True)
class Paths:
    tools_dir: Path
    project_root: Path
    ui_dir: Path
    overlay_dir: Path
    config_path: Path
    ui_prefs_path: Path
    op_log_path: Path
    sync_script: Path
    login_html: Path
    guest_html: Path

    def overlay_file(self, name: str) -> Path:
        return self.overlay_dir / name


def paths_for(tools_dir: Path) -> Paths:
    tools = Path(tools_dir).resolve()
    ui = tools / "ui"
    return Paths(
        tools_dir=tools,
        project_root=tools.parent,
        ui_dir=ui,
        overlay_dir=ui / "overlay",
        config_path=tools / "config.json",
        ui_prefs_path=tools / ".ui_prefs.json",
        op_log_path=tools / "web_operations.log",
        sync_script=tools / "sync_workshop_maps.py",
        login_html=ui / "login.html",
        guest_html=ui / "guest.html",
    )


def default_paths() -> Paths:
    # __file__ = <tools>/l4d2_web/config.py
    return paths_for(Path(__file__).resolve().parents[1])


def load_json_dict(path: Path) -> dict:
    if path.is_file():
        try:
            # utf-8-sig：兼容用记事本/Windows 工具保存过、带 BOM 的 json
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


class RuntimeConfig:
    """config.json / .ui_prefs.json 的读写与默认值补齐。"""

    def __init__(self, paths: Paths, cli_password: str = "") -> None:
        self.paths = paths
        self.cfg: dict = load_json_dict(paths.config_path)
        self.ui_cfg: dict = load_json_dict(paths.ui_prefs_path)

        for key, value in DEFAULT_CFG.items():
            self.cfg.setdefault(key, value)
        for key, value in DEFAULT_UI_CFG.items():
            self.ui_cfg.setdefault(key, value)

        env_pw = os.environ.get("L4D2_WEB_PASS", "").strip()
        if cli_password:
            self.cfg["web_password"] = cli_password
        elif env_pw:
            self.cfg["web_password"] = env_pw
        elif not str(self.cfg.get("web_password") or "").strip():
            import secrets

            self.cfg["web_password"] = secrets.token_urlsafe(10)

        self.save()

    # ---- 便捷读取 ----------------------------------------------------
    @property
    def web_password(self) -> str:
        return str(self.cfg.get("web_password") or "")

    @property
    def left4dead2_dir(self) -> Path | None:
        raw = str(self.cfg.get("left4dead2_dir") or "").strip()
        return Path(raw) if raw else None

    @property
    def library_root(self) -> Path | None:
        raw = str(self.cfg.get("library_root") or "").strip()
        return Path(raw) if raw else None

    @property
    def min_free_gb(self) -> float:
        try:
            return float(self.cfg.get("min_free_gb", 3.0) or 3.0)
        except (TypeError, ValueError):
            return 3.0

    @property
    def settle_seconds(self) -> float:
        try:
            return max(10.0, min(600.0, float(self.cfg.get("ingest_settle_seconds", 60) or 60)))
        except (TypeError, ValueError):
            return 60.0

    @property
    def scan_interval(self) -> float:
        try:
            return max(3.0, min(120.0, float(self.cfg.get("ingest_scan_interval", 8.0) or 8.0)))
        except (TypeError, ValueError):
            return 8.0

    @property
    def query_port(self) -> int:
        try:
            return int(self.cfg.get("server_query_port", 27013) or 27013)
        except (TypeError, ValueError):
            return 27013

    @property
    def query_host(self) -> str:
        return str(self.cfg.get("server_query_host") or "127.0.0.1").strip() or "127.0.0.1"

    @property
    def srcds_session(self) -> str:
        return str(self.cfg.get("srcds_screen_session") or "q3").strip()

    # ---- 持久化 ------------------------------------------------------
    def save(self) -> None:
        self.paths.config_path.write_text(
            json.dumps(self.cfg, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def save_ui(self) -> None:
        self.paths.ui_prefs_path.write_text(
            json.dumps(self.ui_cfg, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def is_cold_mode(self) -> bool:
        lib = self.library_root
        return bool(lib) and (lib / ".cold_mode_enabled").is_file()
