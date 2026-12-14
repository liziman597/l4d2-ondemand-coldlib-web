# -*- coding: utf-8 -*-
"""挂载守护进程（junction_helper.py）的 IPC 协议测试。

不依赖 symlink 权限：只覆盖 PING / 非法 key / 缺 VPK / 冷模式未开启 四条路径。
用 ``--once`` 让守护进程处理一个请求后退出，避免常驻。
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

import fake_env

env = fake_env.build_env()
HELPER = env.tools / "junction_helper.py"


class HelperProtocolTest(unittest.TestCase):
    def setUp(self) -> None:
        base = fake_env.fresh_subdir("helper_proto")
        self.ipc = base / "ipc"
        self.ipc.mkdir(parents=True)
        self.workshop = base / "addons" / "workshop"
        self.workshop.parent.mkdir(parents=True)
        self.lib = base / "lib"
        (self.lib / "_empty").mkdir(parents=True)
        (self.lib / "camp_a").mkdir(parents=True)

    def _run_once(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable, str(HELPER),
                "--no-mutex",
                "--once",
                "--ipc-dir", str(self.ipc),
                "--junction", str(self.workshop),
                "--library", str(self.lib),
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40,
        )

    def _write_req(self, text: str) -> None:
        (self.ipc / "req.txt").write_text(text + "\n", encoding="utf-8")

    def _res(self) -> str:
        return (self.ipc / "res.txt").read_text(encoding="utf-8").strip()

    def test_ping_and_heartbeat(self) -> None:
        self._write_req("PING||42")
        proc = self._run_once()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self._res(), "OK|42|PONG")
        hb = (self.ipc / "heartbeat.txt").read_text(encoding="utf-8").strip()
        self.assertIn("|", hb)
        self.assertGreater(int(hb.split("|")[0]), 1_600_000_000)

    def test_invalid_campaign_key_rejected(self) -> None:
        (self.lib / ".cold_mode_enabled").write_text("1", encoding="utf-8")
        self._write_req("LOAD|../evil|7")
        self._run_once()
        self.assertEqual(self._res(), "ERR|7|invalid_campaign_key")

    def test_missing_vpks_rejected(self) -> None:
        (self.lib / ".cold_mode_enabled").write_text("1", encoding="utf-8")
        self._write_req("LOAD|camp_a|8")
        self._run_once()
        self.assertEqual(self._res(), "ERR|8|campaign_missing_vpks")

    def test_cold_mode_disabled_rejected(self) -> None:
        (self.lib / ".cold_mode_enabled").unlink(missing_ok=True)
        self._write_req("LOAD|camp_a|9")
        self._run_once()
        self.assertEqual(self._res(), "ERR|9|cold_mode_disabled")

    def test_unknown_verb_rejected(self) -> None:
        (self.lib / ".cold_mode_enabled").write_text("1", encoding="utf-8")
        self._write_req("EXPLODE|camp_a|10")
        self._run_once()
        self.assertEqual(self._res(), "ERR|10|unknown_verb")


if __name__ == "__main__":
    unittest.main()
