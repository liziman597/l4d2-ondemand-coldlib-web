# -*- coding: utf-8 -*-
"""诊断能力：UDP 绑定地址探测、A2S 候选地址、守护进程心跳、收纳进度事件。"""

from __future__ import annotations

import time
import unittest
from pathlib import Path
from unittest import mock

import fake_env

env = fake_env.build_env()

import sync_workshop_maps as sync_mod  # noqa: E402

from l4d2_web import coldlib, phrases, serverquery  # noqa: E402
from l4d2_web.config import RuntimeConfig, paths_for  # noqa: E402
from l4d2_web.events import EventHub  # noqa: E402
from l4d2_web.ingest import IngestService  # noqa: E402
from l4d2_web.oplog import OpLog  # noqa: E402
from l4d2_web.tasks import TaskRunner  # noqa: E402

phrases.bind_sync_module(sync_mod)
coldlib.bind_sync_module(sync_mod)


class ProcUdpTest(unittest.TestCase):
    def setUp(self) -> None:
        self.proc = fake_env.fresh_subdir("procnet") / "proc"
        self.proc.mkdir(parents=True, exist_ok=True)
        (self.proc / "udp").write_text(
            "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
            "   0: 0100007F:6985 00000000:0000 07 00000000:00000000 00:00000000 00000000     0"
            "        0 11111 2 ffff8880 100 0 0 10 0\n"
            "   1: 0101007F:6985 00000000:0000 07 00000000:00000000 00:00000000 00000000     0"
            "        0 22222 2 ffff8881 100 0 0 10 0\n"
            "   2: 00000000:1F90 00000000:0000 07 00000000:00000000 00:00000000 00000000     0"
            "        0 33333 2 ffff8882 100 0 0 10 0\n",
            encoding="utf-8",
        )
        (self.proc / "udp6").write_text(
            "  sl  local_address                         remote_address                        st"
            " tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
            "   0: 00000000000000000000000001000000:6985 00000000000000000000000000000000:0000 07"
            " 00000000:00000000 00:00000000 00000000     0        0 44444 2 ffff8883 100 0 0 10 0\n",
            encoding="utf-8",
        )

    def test_decode_ipv4(self) -> None:
        self.assertEqual(serverquery._decode_proc_addr("0100007F"), "127.0.0.1")
        self.assertEqual(serverquery._decode_proc_addr("0101007F"), "127.0.1.1")
        self.assertEqual(serverquery._decode_proc_addr("00000000"), "0.0.0.0")

    def test_decode_ipv6_loopback(self) -> None:
        self.assertEqual(serverquery._decode_proc_addr("00000000000000000000000001000000"), "::1")

    def test_read_bind_addresses(self) -> None:
        found = serverquery.read_udp_bind_addresses(27013, proc_root=str(self.proc))
        self.assertIn("127.0.0.1", found)
        self.assertIn("127.0.1.1", found)
        self.assertNotIn("10.0.0.1", found)

    def test_other_port_ignored(self) -> None:
        found = serverquery.read_udp_bind_addresses(8080, proc_root=str(self.proc))
        self.assertEqual(found, ["0.0.0.0"])

    def test_missing_proc_returns_empty(self) -> None:
        self.assertEqual(serverquery.read_udp_bind_addresses(27013, proc_root="/nonexistent"), [])

    def test_default_proc_root_is_proc_net(self) -> None:
        import inspect
        sig = inspect.signature(serverquery.read_udp_bind_addresses)
        self.assertEqual(sig.parameters["proc_root"].default, "/proc/net")


class CandidateHostTest(unittest.TestCase):
    def test_configured_first_then_discovered(self) -> None:
        with mock.patch.object(serverquery, "read_udp_bind_addresses", return_value=["127.0.1.1"]):
            order = serverquery._candidate_hosts("127.0.0.1", 27013)
        self.assertEqual(order[0], "127.0.0.1")
        self.assertIn("127.0.1.1", order)

    def test_auto_skips_configured(self) -> None:
        with mock.patch.object(serverquery, "read_udp_bind_addresses", return_value=["127.0.1.1"]), \
             mock.patch.object(serverquery, "_detect_local_ipv4", return_value=""):
            order = serverquery._candidate_hosts("auto", 27013)
        self.assertEqual(order, ["127.0.1.1", "127.0.0.1"])

    def test_any_bind_maps_to_loopback(self) -> None:
        with mock.patch.object(serverquery, "read_udp_bind_addresses", return_value=["0.0.0.0"]), \
             mock.patch.object(serverquery, "_detect_local_ipv4", return_value=""):
            order = serverquery._candidate_hosts("", 27013)
        self.assertEqual(order, ["127.0.0.1"])

    def test_any_bind_falls_back_to_local_ipv4(self) -> None:
        with mock.patch.object(serverquery, "read_udp_bind_addresses", return_value=["0.0.0.0"]), \
             mock.patch.object(serverquery, "_detect_local_ipv4", return_value="10.0.0.4"):
            order = serverquery._candidate_hosts("auto", 27013)
        self.assertEqual(order, ["127.0.0.1", "10.0.0.4"])

    def test_public_bind_is_tried(self) -> None:
        with mock.patch.object(serverquery, "read_udp_bind_addresses", return_value=["203.0.113.10"]):
            order = serverquery._candidate_hosts("auto", 27013)
        self.assertIn("203.0.113.10", order)

    def test_probe_closed_port_fails_with_reason(self) -> None:
        result = serverquery.probe_host("127.0.0.1", 9, timeout=0.4)
        self.assertFalse(result["ok"])
        self.assertTrue(result["error"])


class HelperStatusTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = fake_env.fresh_subdir("helper")
        self.srv = self.dir / "left4dead2"
        self.ipc = self.srv / "addons" / "sourcemod" / "data" / "ondemand_maps"
        self.ipc.mkdir(parents=True)

    def test_missing_heartbeat(self) -> None:
        status = coldlib.helper_status(self.srv)
        self.assertFalse(status["online"])
        self.assertFalse(status["found"])
        self.assertIn("未找到心跳文件", status["reason"])

    def test_fresh_heartbeat(self) -> None:
        (self.ipc / "heartbeat.txt").write_text(f"{int(time.time())}|1\n", encoding="utf-8")
        status = coldlib.helper_status(self.srv)
        self.assertTrue(status["online"])
        self.assertLessEqual(status["age_seconds"], 2)
        self.assertTrue(status["cold_mode_flag"])

    def test_stale_heartbeat(self) -> None:
        (self.ipc / "heartbeat.txt").write_text(f"{int(time.time()) - 600}|1\n", encoding="utf-8")
        status = coldlib.helper_status(self.srv)
        self.assertFalse(status["online"])
        self.assertGreaterEqual(status["age_seconds"], 600)
        self.assertIn("分钟", status["reason"])

    def test_malformed_heartbeat(self) -> None:
        (self.ipc / "heartbeat.txt").write_text("garbage-heartbeat\n", encoding="utf-8")
        status = coldlib.helper_status(self.srv)
        self.assertFalse(status["online"])
        self.assertIn("无法解析", status["reason"])

    def test_no_server_dir(self) -> None:
        status = coldlib.helper_status(None)
        self.assertFalse(status["online"])
        self.assertIn("未配置服务端目录", status["reason"])


class IngestProgressTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = fake_env.fresh_subdir("progress")
        for item in (env.srv / "addons").glob("*"):
            if item.is_file():
                item.unlink()
        cfg = RuntimeConfig(paths_for(env.tools))
        cfg.cfg["min_free_gb"] = 0.001
        cfg.save()
        self.hub = EventHub()
        self.oplog = OpLog(Path(self.dir / "ops.log"), self.hub)
        self.tasks = TaskRunner(paths_for(env.tools), self.hub, cfg.is_cold_mode)
        self.service = IngestService(cfg, self.hub, self.oplog, self.tasks, sync_mod)

    def test_collect_emits_moved_stage(self) -> None:
        fake_env.write_vpk(env.srv / "addons" / "progressmap.vpk")
        queue = self.hub.register()
        self.service.collect("测试")
        stages = []
        while not queue.empty():
            import json

            msg = json.loads(queue.get_nowait())
            if msg["event"] == "ingest_progress":
                stages.append(msg["payload"]["stage"])
        self.assertIn("moved", stages)

    def test_emit_stage_calls_on_stage_hook(self) -> None:
        seen = []
        self.service.on_stage = lambda stage, data: seen.append(stage)
        self.service._emit_stage("queued", {"message": "x"})
        self.assertEqual(seen, ["queued"])


if __name__ == "__main__":
    unittest.main()
