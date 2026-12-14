# -*- coding: utf-8 -*-
"""Steam 创意工坊账号与订阅相关逻辑。

工坊页面的浏览/订阅 UI 是开源项目自带的，这一层只做后端对接：
Steam 账号合并、订阅列表读取、云端订阅拉取、退订后的本地缓存清理。
"""

from __future__ import annotations

import base64
import contextvars
import json
import re
import threading
import urllib.request
from pathlib import Path

from .config import RuntimeConfig
from .events import EventHub
from .oplog import OpLog

PAGE_LIMIT = 25
PER_PAGE = 30


def fetch_remote_workshop_subscriptions(steam_auth, account_id: str) -> list[str]:
    """通过已登录的 Steam Community 会话抓取工坊订阅 ID 列表。"""
    session = steam_auth.get_saved_session(account_id)
    if session is None:
        all_sessions = steam_auth.load_saved_sessions()
        if all_sessions:
            session = all_sessions[0]
    if not session:
        return []

    steamid64 = str(session.get("steamid64") or "").strip()
    if not steamid64.isdigit():
        return []

    sid = str(session.get("community_sessionid") or "")
    sls = str(session.get("community_login_secure") or "")
    if not sid or not sls:
        sid, sls = steam_auth._exchange_community_cookie(session)
        if sid and sls:
            session["community_sessionid"] = sid
            session["community_login_secure"] = sls
            steam_auth.save_session_account(session)

    cookie_hdr = f"sessionid={sid}; steamLoginSecure={sls}" if (sid and sls) else ""
    found: list[str] = []
    seen: set[str] = set()

    for page in range(1, PAGE_LIMIT):
        url = (
            f"https://steamcommunity.com/profiles/{steamid64}/myworkshopfiles/"
            f"?appid=550&browsefilter=mysubscriptions&numperpage={PER_PAGE}&p={page}"
        )
        headers = {
            "User-Agent": steam_auth._CHROME_UA,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        if cookie_hdr:
            headers["Cookie"] = cookie_hdr
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                html = steam_auth._read_resp_bytes(resp).decode("utf-8", errors="replace")
        except Exception:
            break

        page_ids = re.findall(r'id="Subscription(\d+)"', html)
        if not page_ids:
            page_ids = re.findall(r"sharedfiles/filedetails/\?id=(\d+)", html)

        new_on_page = 0
        for wid in page_ids:
            if wid.isdigit() and wid not in seen:
                seen.add(wid)
                found.append(wid)
                new_on_page += 1

        if new_on_page == 0 or f"p={page + 1}" not in html:
            break

    return found


def qr_matrix_to_data_uri(steam_auth, url: str) -> str:
    matrix = steam_auth.make_qr_matrix(url)
    n = len(matrix)
    quiet = 3
    dim = n + quiet * 2
    rects: list[str] = []
    for r in range(n):
        c = 0
        while c < n:
            if matrix[r][c]:
                start = c
                while c < n and matrix[r][c]:
                    c += 1
                rects.append(f'<rect x="{start + quiet}" y="{r + quiet}" width="{c - start}" height="1"/>')
            else:
                c += 1
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#FFFFFF"/>'
        f'<g fill="#1C1B19">{"".join(rects)}</g>'
        f"</svg>"
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


class WorkshopService:
    def __init__(
        self,
        cfg: RuntimeConfig,
        hub: EventHub,
        oplog: OpLog,
        steam_auth,
        sync_mod,
        paths,
    ) -> None:
        self.cfg = cfg
        self.hub = hub
        self.oplog = oplog
        self.steam = steam_auth
        self.sync = sync_mod
        self.paths = paths
        self.runtime_sub_added: dict[str, set[str]] = {}
        self.runtime_sub_removed: dict[str, set[str]] = {}
        self.qr_cancel_event = threading.Event()

    # ---- 账号 --------------------------------------------------------
    def merged_accounts(self) -> tuple[list[dict], str]:
        cfg = self.cfg.cfg
        steam_path = self.sync.find_steam_path(cfg)
        local_accs = self.sync.list_steam_accounts(steam_path)
        saved_accs = self.steam.load_saved_sessions()

        merged: list[dict] = []
        seen: set[str] = set()
        local_by_id = {str(a.get("account_id") or ""): a for a in local_accs if a.get("account_id")}
        for acc in saved_accs:
            aid = str(acc.get("account_id") or acc.get("steamid64") or "")
            if not aid or aid in seen:
                continue
            seen.add(aid)
            local_ref = local_by_id.get(aid, {})
            persona = str(acc.get("persona_name") or "")
            acc_name = str(acc.get("account_name") or "")
            if (not persona or persona == acc_name) and local_ref.get("persona_name"):
                persona = str(local_ref["persona_name"])
            merged.append({
                "account_id": aid,
                "steamid64": str(acc.get("steamid64") or ""),
                "account_name": acc_name,
                "persona_name": persona or acc_name or aid,
                "source": "qr",
            })
        for acc in local_accs:
            aid = str(acc.get("account_id") or "")
            if not aid or aid in seen:
                continue
            seen.add(aid)
            merged.append({
                "account_id": aid,
                "steamid64": str(acc.get("steamid64") or ""),
                "account_name": str(acc.get("account_name") or ""),
                "persona_name": str(acc.get("persona_name") or ""),
                "source": "local",
            })

        active_id = str(cfg.get("active_account_id") or "")
        if active_id and not any(x["account_id"] == active_id for x in merged):
            active_id = ""
        if not active_id and merged:
            active_id = merged[0]["account_id"]
        return merged, active_id

    def subscribed_wids(self, account_id: str) -> list[str]:
        aid = str(account_id or "").strip()
        wids: set[str] = set()
        try:
            steam_path = self.sync.find_steam_path(self.cfg.cfg)
            chosen, sub_ids = self.sync.read_steam_subscriptions(steam_path, account_id=aid)
            if chosen and (not aid or str(chosen.get("account_id")) == aid):
                wids.update(str(x) for x in sub_ids)
        except Exception:
            pass
        wids.update(self.runtime_sub_added.get(aid, set()))
        wids.difference_update(self.runtime_sub_removed.get(aid, set()))
        return sorted(wids)

    def select_account(self, account_id: str) -> dict:
        aid = str(account_id or "").strip()
        if aid:
            self.cfg.cfg["active_account_id"] = aid
        else:
            self.cfg.cfg.pop("active_account_id", None)
        self.cfg.save()
        return {"ok": True, "subscribed_wids": self.subscribed_wids(aid)}

    def logout_account(self, account_id: str) -> dict:
        accounts, _ = self.merged_accounts()
        target = next((a for a in accounts if a["account_id"] == str(account_id)), None)
        if not target:
            return {"ok": True, "kind": "none", "accounts": accounts, "active_account_id": ""}
        aid = target["account_id"]
        name = target.get("persona_name") or target.get("account_name") or aid
        if target.get("source") == "qr":
            self.steam.remove_session_account(aid)
        if self.cfg.cfg.get("active_account_id") == aid:
            self.cfg.cfg.pop("active_account_id", None)
            self.cfg.save()
        new_accounts, new_active = self.merged_accounts()
        return {
            "ok": True,
            "kind": target.get("source", "qr"),
            "name": name,
            "accounts": new_accounts,
            "active_account_id": new_active,
        }

    # ---- 二维码登录 --------------------------------------------------
    def start_qr_login(self) -> dict:
        self.qr_cancel_event.set()
        cancel_evt = threading.Event()
        self.qr_cancel_event = cancel_evt
        steam = self.steam

        def worker() -> None:
            try:
                session = steam.begin_qr_auth()
                client_id = session["client_id"]
                request_id = session["request_id"]
                interval = max(2.0, float(session.get("interval", 5.0) or 5.0))
                if cancel_evt.is_set():
                    return
                self.hub.push_event("qr_ready", {
                    "data_uri": qr_matrix_to_data_uri(steam, session["challenge_url"]),
                })
                while not cancel_evt.is_set():
                    if cancel_evt.wait(interval):
                        return
                    res = steam.poll_qr_auth(client_id, request_id)
                    if cancel_evt.is_set():
                        return
                    if res["status"] == "ok":
                        acc = res["account"]
                        steam.save_session_account(acc)
                        self.cfg.cfg["active_account_id"] = acc.get("account_id", "")
                        self.cfg.save()
                        accounts, active_id = self.merged_accounts()
                        self.hub.push_event("qr_success", {
                            "display_name": acc.get("persona_name") or acc.get("account_name") or acc.get("account_id"),
                            "accounts": accounts,
                            "active_account_id": active_id,
                            "subscribed_wids": self.subscribed_wids(active_id),
                        })
                        return
                    if res["status"] == "refresh_qr":
                        client_id = res["client_id"]
                        self.hub.push_event("qr_refresh", {
                            "data_uri": qr_matrix_to_data_uri(steam, res["challenge_url"]),
                        })
            except Exception as exc:
                if not cancel_evt.is_set():
                    self.hub.push_event("qr_error", {"error": str(exc)})

        threading.Thread(target=contextvars.copy_context().run, args=(worker,), daemon=True).start()
        return {"ok": True}

    def cancel_qr_login(self) -> dict:
        self.qr_cancel_event.set()
        return {"ok": True}

    # ---- 工坊浏览 ----------------------------------------------------
    def browse_workshop(self, params: dict) -> dict:
        p = params if isinstance(params, dict) else {}
        req_id = int(p.get("req_id", 0) or 0)
        query = str(p.get("query", "") or "").strip()
        sort = str(p.get("sort", "trend") or "trend")
        days = int(p.get("days", 7) if p.get("days") is not None else 7)
        tags = list(p.get("tags") or [])
        page = int(p.get("page", 1) or 1)
        id_mode = bool(p.get("id_mode", False))
        steam = self.steam
        hub = self.hub

        def worker() -> None:
            try:
                res = steam.browse_workshop(
                    query=query, sort=sort, days=days, tags=tags, page=page, id_mode=id_mode
                )
                res["req_id"] = req_id
                hub.push_event("ws_browse_done", res)
            except Exception as exc:
                hub.push_event("ws_browse_error", {"req_id": req_id, "error": str(exc)})

        threading.Thread(target=contextvars.copy_context().run, args=(worker,), daemon=True).start()
        return {"ok": True}

    def get_workshop_detail(self, wid: str, req_id: int = 0) -> dict:
        clean_id = str(wid or "").strip()
        rid = int(req_id or 0)
        steam = self.steam
        hub = self.hub

        def worker() -> None:
            try:
                detail = steam.get_workshop_detail(clean_id)
                detail["req_id"] = rid
                hub.push_event("ws_detail_done", detail)
            except Exception as exc:
                hub.push_event("ws_detail_error", {"req_id": rid, "wid": clean_id, "error": str(exc)})

        threading.Thread(target=contextvars.copy_context().run, args=(worker,), daemon=True).start()
        return {"ok": True}

    # ---- 订阅 --------------------------------------------------------
    def subscribe(self, account_id: str, wids: list[str], unsubscribe: bool = False) -> dict:
        aid = str(account_id or self.cfg.cfg.get("active_account_id") or "").strip()
        clean_ids = [str(w).strip() for w in (wids or []) if str(w).strip().isdigit()]
        if not clean_ids:
            return {"ok": False, "error": "No valid Workshop IDs"}
        is_unsub = bool(unsubscribe)
        steam = self.steam
        hub = self.hub

        def worker() -> None:
            res = steam.subscribe_workshop_items(aid, clean_ids, unsubscribe=is_unsub)
            succeeded = [str(x) for x in (res.get("succeeded") or [])]
            if succeeded:
                added = self.runtime_sub_added.setdefault(aid, set())
                removed = self.runtime_sub_removed.setdefault(aid, set())
                for wid in succeeded:
                    if is_unsub:
                        added.discard(wid)
                        removed.add(wid)
                    else:
                        removed.discard(wid)
                        added.add(wid)
                action_cn = "取消订阅" if is_unsub else "订阅"
                hub.push_log(f"[完成] Steam 创意工坊{action_cn}成功：{', '.join(succeeded)}")
                if is_unsub:
                    res.update(self.cleanup_unsubscribed_files(succeeded))
            res["account_id"] = aid
            res["subscribed_wids"] = self.subscribed_wids(aid)
            hub.push_event("ws_subscribe_done", res)

        threading.Thread(target=contextvars.copy_context().run, args=(worker,), daemon=True).start()
        return {"ok": True}

    def cleanup_unsubscribed_files(self, wids: list[str]) -> dict:
        raw_manual = self.steam.get_manual_workshop_ids()
        manual_set = set(raw_manual)
        if raw_manual:
            try:
                expanded, _ = self.sync.expand_collections(raw_manual)
                manual_set.update(str(x) for x in expanded)
            except Exception:
                pass

        client_l4d2 = self.sync.resolve_client_l4d2_dir(self.cfg.cfg)
        client_ws_dir = (client_l4d2 / "addons" / "workshop") if str(client_l4d2) else Path("")
        lib = self.cfg.library_root
        lib_root = Path(lib) if lib else Path("")
        ws_cache_dir = (lib_root / "_workshop_cache") if lib else Path("")
        meta_cache_path = (lib_root / "_meta_cache.json") if lib else Path("")
        meta_cache: dict = {}
        if lib and meta_cache_path.is_file():
            try:
                data = json.loads(meta_cache_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    meta_cache = data
            except Exception:
                meta_cache = {}

        deleted_wids: list[str] = []
        kept_manual_wids: list[str] = []
        total_files = 0
        total_bytes = 0
        meta_dirty = False

        def unlink_file(p: Path) -> tuple[bool, int]:
            try:
                if not p.exists() and not p.is_symlink():
                    return False, 0
                size = 0 if p.is_symlink() else p.stat().st_size
                p.unlink()
                return True, size
            except OSError as exc:
                self.hub.push_log(f"[警告] 删除文件失败 ({p}): {exc}")
                return False, 0

        for wid in wids:
            w = str(wid).strip()
            if not w.isdigit():
                continue
            if w in manual_set:
                kept_manual_wids.append(w)
                self.hub.push_log(f"[保留] 工坊 {w} 属于手动添加列表，已保留本地文件不删除。")
                continue

            wid_files = 0
            wid_bytes = 0
            if str(client_l4d2) and client_ws_dir.is_dir():
                for ext in (".vpk", ".jpg", ".png"):
                    ok, size = unlink_file(client_ws_dir / f"{w}{ext}")
                    if ok:
                        wid_files += 1
                        wid_bytes += size

            if lib and ws_cache_dir.is_dir():
                for ext in (".vpk", ".jpg", ".png"):
                    ok, size = unlink_file(ws_cache_dir / f"{w}{ext}")
                    if ok:
                        wid_files += 1
                        wid_bytes += size

            if lib and lib_root.is_dir():
                target_names = {f"{w}.vpk", f"ws_{w}.vpk"}
                for camp_dir in list(lib_root.iterdir()):
                    if not camp_dir.is_dir() or camp_dir.name.startswith(("_", ".")):
                        continue
                    removed_in_camp = False
                    for entry in list(camp_dir.iterdir()):
                        match = entry.name.lower() in target_names
                        if not match and entry.is_symlink():
                            try:
                                if Path(entry.readlink()).name.lower() == f"{w}.vpk":
                                    match = True
                            except OSError:
                                pass
                        if match:
                            ok, _ = unlink_file(entry)
                            if ok:
                                wid_files += 1
                                removed_in_camp = True
                    if removed_in_camp:
                        try:
                            if not any(camp_dir.iterdir()):
                                camp_dir.rmdir()
                        except OSError:
                            pass

            if w in meta_cache:
                meta_cache.pop(w, None)
                meta_dirty = True

            deleted_wids.append(w)
            total_files += wid_files
            total_bytes += wid_bytes
            if wid_files > 0:
                self.oplog.record(
                    "退订清理",
                    f"已删除工坊 {w} 本地缓存（清理 {wid_files} 个文件/链接，释放 {wid_bytes / 1048576.0:.1f} MB）",
                )

        if meta_dirty and lib:
            try:
                meta_cache_path.write_text(json.dumps(meta_cache, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass

        return {
            "deleted_wids": deleted_wids,
            "kept_manual_wids": kept_manual_wids,
            "deleted_files": total_files,
            "freed_bytes": total_bytes,
        }

    # ---- 手动清单 ----------------------------------------------------
    def add_manual_items(self, items: list[dict]) -> dict:
        wids = [str(it.get("wid", "")).strip() for it in (items or []) if str(it.get("wid", "")).strip().isdigit()]
        titles = {str(it.get("wid", "")).strip(): str(it.get("title", "")) for it in (items or [])}
        added = self.steam.add_manual_workshop_ids(wids, titles=titles)
        return {"ok": True, "added": added}

    def delete_manual_items(self, wids: list[str]) -> dict:
        removed = self.steam.remove_manual_workshop_ids([str(w) for w in (wids or [])])
        return {"ok": True, "removed": removed}
