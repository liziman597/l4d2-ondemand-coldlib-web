# -*- coding: utf-8 -*-
"""权限表：游客只能看冷库和服务器信息，管理员不受限。"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

import fake_env

env = fake_env.build_env()

import sync_workshop_maps as sync_mod  # noqa: E402

from l4d2_web import coldlib, mapindex, phrases  # noqa: E402
from l4d2_web.config import RuntimeConfig, paths_for  # noqa: E402
from l4d2_web.events import EventHub  # noqa: E402
from l4d2_web.ingest import IngestService  # noqa: E402
from l4d2_web.mapindex import MapIndex  # noqa: E402
from l4d2_web.oplog import OpLog  # noqa: E402
from l4d2_web.rpc import (  # noqa: E402
    GUEST_ALLOWED,
    ROLE_ADMIN,
    ROLE_GUEST,
    PermissionDeniedError,
    UnknownMethodError,
    WebApi,
)
from l4d2_web.tasks import TaskRunner  # noqa: E402

phrases.bind_sync_module(sync_mod)
coldlib.bind_sync_module(sync_mod)
mapindex.bind_sync_module(sync_mod)


class FakeSteam:
    L4D2_TAG_GROUPS: list = []

    def load_saved_sessions(self):
        return []

    def get_manual_workshop_ids(self):
        return []


class FakeMapIndex:
    def describe(self, _map):
        return None


class FakeQuery:
    def peek(self):
        return self.get()

    def get(self, with_players=True, force=False):
        return {
            "ok": True,
            "name": "Test",
            "map": "c1m2_streets",
            "players": 2,
            "max_players": 8,
            "players_list": [],
            "chapter": 2,
            "chapter_total": 4,
            "campaign": "死亡中心",
        }


def make_api() -> WebApi:
    paths = paths_for(env.tools)
    cfg = RuntimeConfig(paths)
    cfg.cfg["left4dead2_dir"] = str(env.srv)
    cfg.cfg["library_root"] = str(env.lib)
    cfg.save()
    hub = EventHub()
    oplog = OpLog(Path(fake_env.fresh_subdir("perm_ops")) / "ops.log", hub)
    tasks = TaskRunner(paths, hub, cfg.is_cold_mode)
    ingest = IngestService(cfg, hub, oplog, tasks, sync_mod)
    api = WebApi(
        cfg=cfg,
        paths=paths,
        hub=hub,
        oplog=oplog,
        tasks=tasks,
        ingest=ingest,
        map_index=MapIndex(env.srv),
        sync_mod=sync_mod,
        steam_mod=FakeSteam(),
    )
    api.query = FakeQuery()
    return api


class GuestPermissionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.api = make_api()

    def test_whitelist_is_minimal(self) -> None:
        self.assertEqual(GUEST_ALLOWED, {"get_initial_state", "list_cold_campaigns", "get_server_info"})

    def test_guest_can_list_campaigns(self) -> None:
        data = self.api.dispatch("list_cold_campaigns", [], ROLE_GUEST)
        self.assertTrue(data.get("ok"))

    def test_guest_can_read_server_info(self) -> None:
        data = self.api.dispatch("get_server_info", [], ROLE_GUEST)
        self.assertTrue(data.get("ok"))
        self.assertEqual(data.get("players"), 2)

    def test_guest_initial_state_hides_admin_data(self) -> None:
        data = self.api.dispatch("get_initial_state", [], ROLE_GUEST)
        self.assertEqual(data["role"], ROLE_GUEST)
        self.assertNotIn("cfg", data)
        self.assertNotIn("op_logs", data)
        self.assertNotIn("disk", data)
        self.assertIn("cold_campaigns", data)
        self.assertIn("server_info", data)

    def test_guest_is_denied_mutations(self) -> None:
        forbidden = [
            ("delete_cold_vpks", [[{"key": "a", "vpk": "a.vpk"}]]),
            ("delete_cold_campaigns", [["a"]]),
            ("ingest_addons_maps", []),
            ("get_op_logs", []),
            ("clear_op_logs", []),
            ("set_auto_ingest", [False]),
            ("set_min_free_gb", [10]),
            ("set_ingest_settle_seconds", [30]),
            ("save_paths", ["/x", "", "", ""]),
            ("save_ui_prefs", ["dark", "zh", False]),
            ("rebuild_index", []),
            ("enable_cold_mode", []),
            ("disable_cold_mode", []),
            ("download_selected", [["123"]]),
            ("check_subscriptions", [""]),
            ("select_account", [""]),
            ("logout_account", [""]),
            ("start_qr_login", []),
            ("browse_workshop", [{}]),
            ("get_sync_report", []),
            ("list_server_dirs", ["/"]),
            ("get_disk_status", []),
            ("stop_task", []),
            ("reload_translations", []),
            ("translation_status", []),
            ("probe_a2s", []),
            ("save_query_host", ["127.0.0.1"]),
        ]
        for method, args in forbidden:
            with self.subTest(method=method):
                with self.assertRaises(PermissionDeniedError):
                    self.api.dispatch(method, args, ROLE_GUEST)

    def test_guest_cannot_reach_private_helper(self) -> None:
        with self.assertRaises(UnknownMethodError):
            self.api.dispatch("_lib_size", [], ROLE_GUEST)

    def test_unknown_role_is_rejected(self) -> None:
        with self.assertRaises(PermissionDeniedError):
            self.api.dispatch("list_cold_campaigns", [], "anonymous")


class AdminPermissionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.api = make_api()
        self.api.tasks.run_sync = mock.MagicMock(return_value={"ok": True})
        self.api.ingest.start_ingest = mock.MagicMock(return_value={"ok": True})
        self.api.workshop.browse_workshop = mock.MagicMock(return_value={"ok": True})
        self.api.workshop.start_qr_login = mock.MagicMock(return_value={"ok": True})
        self.api.workshop.select_account = mock.MagicMock(return_value={"ok": True})
        self.api.workshop.logout_account = mock.MagicMock(return_value={"ok": True})
        self.api.workshop.subscribe = mock.MagicMock(return_value={"ok": True})
        self.api.query.candidates = mock.MagicMock(return_value=["127.0.0.1"])
        self.api.query.refresh_host = mock.MagicMock(return_value={"ok": True})
        mock.patch("l4d2_web.rpc.probe_host", return_value={
            "host": "127.0.0.1", "port": 27013, "ok": True, "error": "",
            "elapsed_ms": 3, "raw_hex": "", "name": "S", "map": "c1m2_streets",
            "players": 1, "max_players": 8,
        }).start()
        self.addCleanup(mock.patch.stopall)

    def test_admin_can_read_op_logs(self) -> None:
        data = self.api.dispatch("get_op_logs", [], ROLE_ADMIN)
        self.assertIn("lines", data)

    def test_admin_initial_state_hides_password(self) -> None:
        data = self.api.dispatch("get_initial_state", [], ROLE_ADMIN)
        self.assertEqual(data["role"], ROLE_ADMIN)
        self.assertNotIn("web_password", data["cfg"])
        self.assertIn("cold_campaigns", data)
        self.assertIn("disk", data)

    def test_admin_mutations_allowed(self) -> None:
        ok_calls = [
            ("ingest_addons_maps", []),
            ("rebuild_index", []),
            ("enable_cold_mode", []),
            ("disable_cold_mode", []),
            ("set_auto_ingest", [True]),
            ("set_min_free_gb", [3]),
            ("set_ingest_settle_seconds", [45]),
            ("reload_translations", []),
            ("translation_status", []),
            ("probe_a2s", []),
            ("save_query_host", ["127.0.1.1", 27013]),
            ("save_ui_prefs", ["dark", "zh", False]),
            ("get_disk_status", []),
            ("list_cold_campaigns", []),
            ("get_server_info", [False]),
            ("browse_workshop", [{}]),
            ("start_qr_login", []),
            ("select_account", [""]),
            ("select_account", ["123"]),
            ("get_sync_report", []),
            ("win_close", []),
        ]
        for method, args in ok_calls:
            with self.subTest(method=method):
                data = self.api.dispatch(method, args, ROLE_ADMIN)
                self.assertIsInstance(data, dict)

    def test_admin_delete_empty_selection(self) -> None:
        data = self.api.dispatch("delete_cold_campaigns", [[]], ROLE_ADMIN)
        self.assertFalse(data.get("ok"))

    def test_admin_unknown_method(self) -> None:
        with self.assertRaises(UnknownMethodError):
            self.api.dispatch("no_such_method", [], ROLE_ADMIN)

    def test_bad_args_raise_type_error(self) -> None:
        with self.assertRaises(TypeError):
            self.api.dispatch("save_ui_prefs", ["dark", "zh", False, "extra"], ROLE_ADMIN)


if __name__ == "__main__":
    unittest.main()
