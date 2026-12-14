# -*- coding: utf-8 -*-
"""RPC 层：前端调用面 + 权限表。

``WebApi.dispatch(method, args, role)`` 是唯一入口：

* 方法不存在 → :class:`UnknownMethodError`（HTTP 400）
* 游客调用非白名单方法 → :class:`PermissionDeniedError`（HTTP 403）
* 业务异常 → 由 HTTP 层转成 500

前端隐藏按钮只是体验层，真正的权限控制在这里。
"""

from __future__ import annotations

import json
import tempfile
import threading
import time
from pathlib import Path

from . import coldlib, disk, phrases
from .config import Paths, RuntimeConfig
from .events import EventHub
from .ingest import IngestService
from .mapindex import MapIndex
from .oplog import OpLog
from .serverquery import ServerQuery, probe_host
from .tasks import TaskRunner, try_reload_srcds_plugin
from .translations import TranslationIndex
from .workshop import WorkshopService, fetch_remote_workshop_subscriptions

ROLE_ADMIN = "admin"
ROLE_GUEST = "guest"

# 游客唯一可见的能力：看冷库列表 + 看服务器信息
GUEST_ALLOWED: frozenset[str] = frozenset({
    "get_initial_state",
    "list_cold_campaigns",
    "get_server_info",
})

DIR_SIZE_CACHE_TTL = 60.0


class RpcError(Exception):
    status = 500


class UnknownMethodError(RpcError):
    status = 400


class PermissionDeniedError(RpcError):
    status = 403


class WebApi:
    def __init__(
        self,
        cfg: RuntimeConfig,
        paths: Paths,
        hub: EventHub,
        oplog: OpLog,
        tasks: TaskRunner,
        ingest: IngestService,
        map_index: MapIndex,
        sync_mod,
        steam_mod=None,
    ) -> None:
        if steam_mod is None:  # 延迟导入，测试环境可以只测权限与冷库
            import steam_auth as steam_mod  # type: ignore[no-redef]
        self.cfg = cfg
        self.paths = paths
        self.hub = hub
        self.oplog = oplog
        self.tasks = tasks
        self.ingest = ingest
        self.map_index = map_index
        self.sync = sync_mod
        self.steam = steam_mod
        self.translations = TranslationIndex(cfg.left4dead2_dir)
        if hasattr(map_index, "translations") and map_index.translations is None:
            map_index.translations = self.translations
        self.workshop = WorkshopService(cfg, hub, oplog, steam_mod, sync_mod, paths)
        self.query = ServerQuery(lambda: cfg.query_host, lambda: cfg.query_port, map_index)
        self.ingest.translations = self.translations
        self.ingest.on_stage = self._on_ingest_stage
        self._lib_size_cache: tuple[float, int] = (0.0, 0)
        self.tasks.on_task_done = self._after_task
        self._lock = threading.Lock()

    # ==================================================================
    # 分发与权限
    # ==================================================================
    def dispatch(self, method: str, args: list, role: str) -> dict:
        method = str(method or "").strip()
        if not method or method.startswith("_") or not hasattr(self, method):
            raise UnknownMethodError(f"unknown_method:{method}")
        if role == ROLE_GUEST and method not in GUEST_ALLOWED:
            raise PermissionDeniedError(f"guest_forbidden:{method}")
        if role not in (ROLE_ADMIN, ROLE_GUEST):
            raise PermissionDeniedError("unauthorized")

        if method == "get_initial_state":
            return self.get_initial_state(role)

        fn = getattr(self, method)
        if not callable(fn):
            raise UnknownMethodError(f"unknown_method:{method}")
        result = fn(*(args or []))
        if isinstance(result, dict):
            return result
        return {"result": result}

    # ==================================================================
    # 状态与概览
    # ==================================================================
    def get_initial_state(self, role: str = ROLE_ADMIN) -> dict:
        campaigns = coldlib.list_cold_campaigns(
            self.cfg.left4dead2_dir, self.cfg.library_root, self.translations
        )

        if role == ROLE_GUEST:
            return {
                "role": ROLE_GUEST,
                "is_web": True,
                "ui_cfg": dict(self.cfg.ui_cfg),
                "cold_campaigns": self._guest_campaigns(campaigns),
                "server_info": self.query.peek(),
            }

        accounts, active_id = self.workshop.merged_accounts()
        manual_wids = (
            list(self.steam.get_manual_workshop_ids())
            if hasattr(self.steam, "get_manual_workshop_ids")
            else []
        )
        return {
            "role": ROLE_ADMIN,
            "cfg": self._public_cfg(),
            "ui_cfg": dict(self.cfg.ui_cfg),
            "accounts": accounts,
            "active_account_id": active_id,
            "cold_mode": self.cfg.is_cold_mode(),
            "running": self.tasks.is_busy(),
            "is_maximized": True,
            "tag_groups": getattr(self.steam, "L4D2_TAG_GROUPS", []),
            "manual_wids": manual_wids,
            "subscribed_wids": self.workshop.subscribed_wids(active_id),
            "disk": self.get_disk_status(),
            "cold_campaigns": campaigns,
            "op_logs": self.oplog.read(200),
            "server_info": self.query.peek(),
            "is_web": True,
        }

    @staticmethod
    def _guest_campaigns(campaigns: dict) -> dict:
        """游客只拿到展示所需字段，不含底层路径。"""
        items = []
        for camp in campaigns.get("campaigns") or []:
            items.append({
                "key": camp.get("key"),
                "display": camp.get("display"),
                "mission": camp.get("mission"),
                "chapter_count": camp.get("chapter_count"),
                "first_map": camp.get("first_map"),
                "chapters": camp.get("chapters"),
                "vpks": [
                    {"name": v.get("name"), "size_bytes": v.get("size_bytes"), "mtime_str": v.get("mtime_str")}
                    for v in (camp.get("vpks") or [])
                ],
                "vpk_count": camp.get("vpk_count"),
                "size_bytes": camp.get("size_bytes"),
                "max_mtime": camp.get("max_mtime"),
                "max_mtime_str": camp.get("max_mtime_str"),
                "source": camp.get("source"),
                "is_mounted": camp.get("is_mounted"),
            })
        return {
            "ok": True,
            "campaigns": items,
            "mounted_key": campaigns.get("mounted_key", ""),
            "mounted_display": campaigns.get("mounted_display", ""),
            "total_bytes": campaigns.get("total_bytes", 0),
        }

    def _public_cfg(self) -> dict:
        return {k: v for k, v in self.cfg.cfg.items() if k != "web_password"}

    def _lib_size(self) -> int:
        lib = self.cfg.library_root
        if not lib or not Path(lib).is_dir():
            return 0
        now = time.monotonic()
        cached_at, value = self._lib_size_cache
        if now - cached_at < DIR_SIZE_CACHE_TTL:
            return value
        value = disk.dir_size_bytes(Path(lib), max_depth=2)
        self._lib_size_cache = (now, value)
        return value

    def get_disk_status(self) -> dict:
        srv = self.cfg.left4dead2_dir
        lib = self.cfg.library_root
        pending = self.ingest.pending_names()
        mounted_key = coldlib.read_mounted_key(srv)
        helper = coldlib.helper_status(srv)
        return disk.get_disk_status(
            lib_dir=lib,
            srv_dir=srv,
            min_free_gb=self.cfg.min_free_gb,
            auto_ingest_addons=bool(self.cfg.cfg.get("auto_ingest_addons", True)),
            cold_mode=self.cfg.is_cold_mode(),
            campaign_count=disk.count_campaign_dirs(lib),
            pending_count=len(pending),
            pending_names=pending,
            mounted_key=mounted_key,
            mounted_display=coldlib.mounted_display_name(srv, mounted_key, self.translations),
            helper_alive=bool(helper.get("online")),
            helper=helper,
            cold_cache_bytes=self._lib_size(),
        )

    # ==================================================================
    # 冷库
    # ==================================================================
    def list_cold_campaigns(self) -> dict:
        return coldlib.list_cold_campaigns(
            self.cfg.left4dead2_dir, self.cfg.library_root, self.translations
        )

    def delete_cold_vpks(self, items: list[dict] | None = None) -> dict:
        result = coldlib.delete_cold_vpks(
            self.cfg.left4dead2_dir, self.cfg.library_root, items or [], self.oplog
        )
        if result.get("deleted_parts"):
            self._refresh_index()
        return self._with_snapshot(result)

    def delete_cold_campaigns(self, keys: list[str] | None = None) -> dict:
        result = coldlib.delete_cold_campaigns(
            self.cfg.left4dead2_dir, self.cfg.library_root, keys or [], self.oplog
        )
        if result.get("deleted"):
            self._refresh_index()
        return self._with_snapshot(result)

    def rename_cold_campaign(self, mission_key: str = "", new_display: str = "") -> dict:
        result = phrases.set_campaign_display_name(
            self.cfg.left4dead2_dir,
            mission_key,
            new_display,
            oplog=self.oplog,
            translations=self.translations,
        )
        if result.get("ok"):
            reloaded = try_reload_srcds_plugin(target_session=self.cfg.srcds_session)
            if reloaded:
                self.hub.push_log(f"[插件] 已自动通知服务器终端重载战役译名 ({', '.join(reloaded)})")
            return self._with_snapshot(result)
        return result

    def rename_cold_vpk(self, key: str = "", old_vpk: str = "", new_name: str = "") -> dict:
        result = coldlib.rename_cold_vpk(
            self.cfg.left4dead2_dir,
            self.cfg.library_root,
            key,
            old_vpk,
            new_name,
            self.oplog,
        )
        if result.get("ok"):
            self._refresh_index()
            return self._with_snapshot(result)
        return result

    def switch_cold_map(self, key: str = "", map_name: str = "") -> dict:
        result = coldlib.switch_cold_campaign_map(
            self.cfg.left4dead2_dir,
            self.cfg.library_root,
            key,
            map_name,
            self.cfg.srcds_session,
            self.oplog,
            self.translations,
        )
        if result.get("ok"):
            return self._with_snapshot(result)
        return result

    def _with_snapshot(self, result: dict) -> dict:
        snapshot = self.get_disk_status()
        campaigns = self.list_cold_campaigns()
        self.hub.push_event("disk_status", snapshot)
        self.hub.push_event("cold_campaigns", campaigns)
        result["disk"] = snapshot
        result["campaigns_data"] = campaigns
        return result

    def ingest_addons_maps(self) -> dict:
        return self.ingest.start_ingest(trigger="手动收纳")

    def _refresh_index(self, fallback_names: dict[str, str] | None = None) -> None:
        result = self.tasks.run_sync(
            ["--no-download"],
            "refresh",
            on_success=lambda: self._after_index(fallback_names),
        )
        if not result.get("ok"):
            self.hub.push_log("[提示] 有任务正在运行，索引刷新已跳过；稍后可在管理页点「重建索引」。")

    def _after_index(self, fallback_names: dict[str, str] | None = None) -> None:
        try:
            phrases.sync_missing_mission_phrases(
                self.cfg.left4dead2_dir,
                self.list_cold_campaigns().get("campaigns") or [],
                self.oplog,
                fallback_names,
                self.translations,
            )
        except Exception as exc:  # pragma: no cover
            self.hub.push_log(f"[WARN] 翻译同步失败: {exc}")
        reloaded = try_reload_srcds_plugin(target_session=self.cfg.srcds_session)
        if reloaded:
            self.hub.push_log(f"[插件] 已自动通知服务器终端重载冷库列表 ({', '.join(reloaded)})")
        else:
            self.hub.push_log("[提示] 索引已更新，游戏内聊天框输入 !od_reload 即可同步最新菜单。")

    def _after_task(self, kind: str, rc: int, was_stopped: bool) -> None:
        try:
            self._lib_size_cache = (0.0, 0)
            self.hub.push_event("disk_status", self.get_disk_status())
            self.hub.push_event("cold_campaigns", self.list_cold_campaigns())
        except Exception:  # pragma: no cover
            pass

    def _on_ingest_stage(self, stage: str, data: dict) -> None:
        """收纳中途就刷新一次，避免"点了按钮十几秒没反应"。"""
        if stage not in ("moved", "done", "error"):
            return
        try:
            self._lib_size_cache = (0.0, 0)
            self.hub.push_event("disk_status", self.get_disk_status())
            self.hub.push_event("cold_campaigns", self.list_cold_campaigns())
        except Exception:  # pragma: no cover
            pass

    # ==================================================================
    # 服务器信息（A2S）
    # ==================================================================
    def get_server_info(self, with_players: bool = True, force: bool = False) -> dict:
        return self.query.get(with_players=bool(with_players), force=bool(force))

    def probe_a2s(self) -> dict:
        """逐个探测候选地址，返回每个地址的真实失败原因（排障用）。"""
        from .serverquery import read_udp_bind_addresses

        port = self.cfg.query_port
        configured = self.cfg.query_host
        candidates = self.query.candidates()
        results = [probe_host(host, port, timeout=1.0) for host in candidates]
        binds = read_udp_bind_addresses(port)
        winner = next((r["host"] for r in results if r.get("ok")), "")
        return {
            "ok": True,
            "port": port,
            "configured_host": configured,
            "bind_addresses": binds,
            "results": results,
            "winner": winner,
        }

    def save_query_host(self, host: str = "", port: int = 0) -> dict:
        clean = str(host or "").strip()
        if clean:
            self.cfg.cfg["server_query_host"] = clean
        if port:
            try:
                self.cfg.cfg["server_query_port"] = int(port)
            except (TypeError, ValueError):
                pass
        self.cfg.save()
        self.oplog.record("系统设置", f"A2S 查询地址改为 {self.cfg.query_host}:{self.cfg.query_port}")
        info = self.query.refresh_host()
        return {"ok": True, "host": self.cfg.query_host, "port": self.cfg.query_port, "info": info}

    # ==================================================================
    # 翻译
    # ==================================================================
    def reload_translations(self) -> dict:
        """重新读取 missions_name / maps_map 等翻译文件，立刻反映到网页列表。"""
        before = {c["key"]: c.get("display", "") for c in self.list_cold_campaigns().get("campaigns") or []}
        self.translations.invalidate()
        stats = self.translations.stats()
        data = self.list_cold_campaigns()
        after = {c["key"]: c.get("display", "") for c in data.get("campaigns") or []}
        changed = [
            {"key": key, "before": before.get(key, ""), "after": value}
            for key, value in after.items()
            if before.get(key, "") != value
        ]
        self.hub.push_event("cold_campaigns", data)
        self.oplog.record(
            "翻译重读",
            f"重新读取 {stats.get('existing_count', 0)} 个翻译文件（{stats.get('total_entries', 0)} 条词条），"
            f"{len(changed)} 张战役名称发生变化",
        )
        return {
            "ok": True,
            "stats": stats,
            "changed": changed,
            "campaigns_data": data,
            "hint": "网页名称已更新；如需游戏内菜单同步，请点「重建索引」。",
        }

    def translation_status(self) -> dict:
        return {"ok": True, "stats": self.translations.stats()}

    # ==================================================================
    # 操作日志
    # ==================================================================
    def get_op_logs(self) -> dict:
        return self.oplog.read(200)

    def clear_op_logs(self) -> dict:
        return self.oplog.clear()

    # ==================================================================
    # 设置
    # ==================================================================
    def set_auto_ingest(self, enabled: bool = True) -> dict:
        self.cfg.cfg["auto_ingest_addons"] = bool(enabled)
        self.cfg.save()
        self.oplog.record("系统设置", f"已{'开启' if enabled else '关闭'} addons/ 根目录自动收纳监听")
        snapshot = self.get_disk_status()
        self.hub.push_event("disk_status", snapshot)
        return {"ok": True, "disk": snapshot}

    def set_min_free_gb(self, gb: float = 3.0) -> dict:
        try:
            value = max(0.5, min(50.0, float(gb or 3.0)))
        except (TypeError, ValueError):
            value = 3.0
        self.cfg.cfg["min_free_gb"] = round(value, 1)
        self.cfg.save()
        snapshot = self.get_disk_status()
        self.hub.push_event("disk_status", snapshot)
        self.oplog.record("磁盘监控", f"已将云硬盘安全保留阈值调整为 {value:.1f} GB")
        return {"ok": True, "disk": snapshot}

    def set_ingest_settle_seconds(self, seconds: float = 60) -> dict:
        try:
            value = max(10.0, min(600.0, float(seconds or 60)))
        except (TypeError, ValueError):
            value = 60.0
        self.cfg.cfg["ingest_settle_seconds"] = int(value)
        self.cfg.save()
        self.oplog.record("系统设置", f"自动收纳静默窗口已调整为 {int(value)} 秒")
        return {"ok": True, "settle_seconds": int(value)}

    def save_ui_prefs(self, theme: str = "light", lang: str = "zh", log_collapsed: bool = False) -> dict:
        self.cfg.ui_cfg["theme"] = "dark" if theme == "dark" else "light"
        self.cfg.ui_cfg["lang"] = "en" if lang == "en" else "zh"
        self.cfg.ui_cfg["log_collapsed"] = bool(log_collapsed)
        self.cfg.save_ui()
        return {"ok": True}

    def save_paths(self, srv: str = "", client: str = "", lib: str = "", steamcmd: str = "") -> dict:
        srv_str = (srv or "").strip()
        client_str = (client or "").strip()
        lib_str = (lib or "").strip()
        steamcmd_str = (steamcmd or "").strip()
        cfg = self.cfg.cfg

        if srv_str:
            p = Path(srv_str)
            if (p / "left4dead2" / "addons").is_dir() or (p / "left4dead2" / "gameinfo.txt").is_file():
                p = p / "left4dead2"
            cfg["left4dead2_dir"] = str(p)
            cfg["server_root"] = str(p.parent) if p.name.lower() == "left4dead2" else str(p)
        else:
            cfg.pop("left4dead2_dir", None)
            cfg.pop("server_root", None)

        if client_str:
            cp = Path(client_str)
            if (cp / "left4dead2" / "addons").is_dir() or (cp / "left4dead2" / "gameinfo.txt").is_file():
                cp = cp / "left4dead2"
            cfg["client_left4dead2_dir"] = str(cp)
            cfg["client_root"] = str(cp.parent) if cp.name.lower() == "left4dead2" else str(cp)
        else:
            cfg.pop("client_left4dead2_dir", None)
            cfg.pop("client_root", None)

        if lib_str:
            cfg["library_root"] = lib_str
        else:
            cfg.pop("library_root", None)

        if steamcmd_str:
            sp = Path(steamcmd_str)
            if sp.is_dir():
                for candidate in ("steamcmd.sh", "steamcmd", "steamcmd.exe"):
                    if (sp / candidate).is_file():
                        sp = sp / candidate
                        break
            cfg["steamcmd_exe"] = str(sp)
        else:
            cfg.pop("steamcmd_exe", None)

        self.cfg.save()
        accounts, active_id = self.workshop.merged_accounts()
        snapshot = self.get_disk_status()
        self.hub.push_event("disk_status", snapshot)
        return {
            "ok": True,
            "cfg": self._public_cfg(),
            "cold_mode": self.cfg.is_cold_mode(),
            "accounts": accounts,
            "active_account_id": active_id,
            "addons_copied": 0,
            "disk": snapshot,
        }

    def list_server_dirs(self, base_path: str = "") -> dict:
        raw = (base_path or "").strip() or "/"
        p = Path(raw)
        if not p.exists() or not p.is_dir():
            p = Path("/")
        dirs: list[dict] = []
        if p.parent != p:
            dirs.append({"name": ".. (上级目录)", "path": str(p.parent)})
        try:
            for entry in sorted(p.iterdir(), key=lambda x: x.name.lower()):
                if entry.is_dir():
                    dirs.append({"name": entry.name, "path": str(entry)})
        except OSError as exc:
            return {"ok": False, "error": str(exc), "current": str(p), "dirs": dirs}
        return {"ok": True, "current": str(p), "dirs": dirs}

    def browse_path(self, kind: str = "") -> dict:
        return {"cancelled": True, "web_browse": True, "kind": kind}

    # ==================================================================
    # 索引 / 冷模式 / 任务
    # ==================================================================
    def rebuild_index(self) -> dict:
        if not self.cfg.left4dead2_dir or not self.cfg.library_root:
            return {"ok": False, "error_key": "need_paths"}
        return self.tasks.run_sync(["--no-download"], "index", on_success=self._after_index)

    def enable_cold_mode(self) -> dict:
        if not self.cfg.left4dead2_dir or not self.cfg.library_root:
            return {"ok": False, "error_key": "need_paths"}
        return self.tasks.run_sync(
            ["--enable-cold-mode", "--no-download"], "enable", on_success=self._after_index
        )

    def disable_cold_mode(self) -> dict:
        if not self.cfg.left4dead2_dir or not self.cfg.library_root:
            return {"ok": False, "error_key": "need_paths"}
        return self.tasks.run_sync(["--disable-cold-mode"], "disable")

    def stop_task(self) -> dict:
        self.tasks.stop()
        return {"ok": True}

    # ==================================================================
    # 工坊
    # ==================================================================
    def select_account(self, account_id: str = "") -> dict:
        return self.workshop.select_account(account_id)

    def logout_account(self, account_id: str = "") -> dict:
        return self.workshop.logout_account(account_id)

    def start_qr_login(self) -> dict:
        return self.workshop.start_qr_login()

    def cancel_qr_login(self) -> dict:
        return self.workshop.cancel_qr_login()

    def check_subscriptions(self, account_id: str = "") -> dict:
        aid = str(account_id or self.cfg.cfg.get("active_account_id") or "").strip()
        tmp = Path(tempfile.gettempdir()) / "l4d2_ondemand_subs.json"
        args = ["--list-subscriptions-json", str(tmp)]
        if aid:
            args.extend(["--account-id", aid])

        def pre_fetch() -> None:
            try:
                remote_wids = fetch_remote_workshop_subscriptions(self.steam, aid)
                if remote_wids:
                    self.hub.push_log(f"[工坊] 已从 Steam 云端同步账号订阅列表（共 {len(remote_wids)} 项）...")
                    (self.paths.tools_dir / ".remote_subscriptions.json").write_text(
                        json.dumps({"account_id": aid, "wids": remote_wids}, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
            except Exception as exc:
                self.hub.push_log(f"[警告] 拉取云端订阅列表失败，将仅扫描本地与手动清单：{exc}")

            def on_success() -> None:
                try:
                    if tmp.is_file():
                        data = json.loads(tmp.read_text(encoding="utf-8"))
                        self.hub.push_event("subscriptions", {"items": data.get("items", [])})
                except Exception as exc:
                    self.hub.push_log(f"[WARN] 解析订阅列表失败: {exc}")

            self.tasks.run_sync(args, "check_subs", on_success=on_success)

        threading.Thread(target=pre_fetch, daemon=True).start()
        return {"ok": True}

    def download_selected(self, wids: list[str] | None = None) -> dict:
        if not self.cfg.library_root:
            return {"ok": False, "error_key": "need_lib"}
        clean = [str(w).strip() for w in (wids or []) if str(w).strip().isdigit()]
        if not clean:
            return {"ok": False, "error_key": "no_selection"}

        snapshot = self.get_disk_status()
        min_free_bytes = int(snapshot["min_free_gb"] * (1024 ** 3))
        if snapshot["lib_free"] <= min_free_bytes:
            msg = (
                f"[磁盘保护] 拦截下载：云硬盘当前仅剩 {snapshot['lib_free'] / (1024 ** 3):.2f} GB，"
                f"已低于安全保留红线 ({snapshot['min_free_gb']:.1f} GB)！请先清理冷库旧图或调低保留阈值。"
            )
            self.hub.push_log(msg)
            return {"ok": False, "error": msg}

        try:
            details = self.sync.query_workshop_details(clean)
            est_bytes = sum(int((details.get(w) or {}).get("file_size", 0) or 0) for w in clean)
        except Exception:
            est_bytes = 0

        if est_bytes > 0 and (snapshot["lib_free"] - est_bytes) < min_free_bytes:
            msg = (
                f"[磁盘保护] 拦截下载：所选 {len(clean)} 个文件预计占用 {est_bytes / (1024 ** 3):.2f} GB，"
                f"下载后云硬盘仅剩 {(snapshot['lib_free'] - est_bytes) / (1024 ** 3):.2f} GB"
                f"（当前可用 {snapshot['lib_free'] / (1024 ** 3):.2f} GB，"
                f"安全保留 {snapshot['min_free_gb']:.1f} GB）！"
            )
            self.hub.push_log(msg)
            return {"ok": False, "error": msg}

        return self.tasks.run_sync(["--download-ids", ",".join(clean)], "download")

    def search_workshop(self, query: str = "") -> dict:
        return self.workshop.browse_workshop({"query": str(query or "").strip(), "sort": "textsearch", "page": 1})

    def browse_workshop(self, params: dict | None = None) -> dict:
        return self.workshop.browse_workshop(params or {})

    def get_workshop_detail(self, wid: str = "", req_id: int = 0) -> dict:
        return self.workshop.get_workshop_detail(wid, req_id)

    def subscribe_workshop(self, account_id: str = "", wids: list[str] | None = None, unsubscribe: bool = False) -> dict:
        return self.workshop.subscribe(account_id, wids or [], unsubscribe)

    def add_manual_items(self, items: list[dict] | None = None) -> dict:
        return self.workshop.add_manual_items(items or [])

    def delete_manual_items(self, wids: list[str] | None = None) -> dict:
        return self.workshop.delete_manual_items(wids or [])

    def get_sync_report(self) -> dict:
        lib = self.cfg.library_root
        if not lib:
            return {"ok": False, "exists": False}
        report = Path(lib) / "_sync_report.txt"
        if not report.is_file():
            return {"ok": True, "exists": False, "path": str(report)}
        text = report.read_text(encoding="utf-8", errors="replace")
        return {"ok": True, "exists": True, "content": text, "path": str(report)}

    def open_sync_report_external(self) -> dict:
        return {"ok": True, "url": "/report"}

    # ==================================================================
    # 浏览器语义适配（web 版没有原生窗口）
    # ==================================================================
    def open_external_url(self, url: str = "") -> dict:
        return {"ok": True, "url": str(url or "").strip()}

    def open_steam_client_item(self, wid: str = "") -> dict:
        clean_id = str(wid or "").strip()
        return {"ok": True, "url": f"https://steamcommunity.com/sharedfiles/filedetails/?id={clean_id}"}

    def relaunch_as_admin(self) -> dict:
        return {"ok": False}

    def win_start_drag(self) -> dict:
        return {"ok": False}

    def win_minimize(self) -> dict:
        return {"ok": True}

    def win_toggle_maximize(self) -> dict:
        return {"maximized": True}

    def win_close(self) -> dict:
        return {"ok": True}
