# -*- coding: utf-8 -*-
"""同步脚本子进程的运行与互斥。

``sync_workshop_maps.py`` 是唯一会改索引的进程，同一时刻只允许跑一个；
所有会写冷库的操作（收纳、重建索引、下载、开关冷模式）都先 ``reserve()``。
"""

from __future__ import annotations

import contextvars
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from .config import Paths
from .events import EventHub

LOG_FLUSH_LINES = 24
LOG_FLUSH_INTERVAL = 0.05


class TaskRunner:
    def __init__(self, paths: Paths, hub: EventHub, cold_mode_provider) -> None:
        self.paths = paths
        self.hub = hub
        self._cold_mode = cold_mode_provider
        self.proc: subprocess.Popen | None = None
        self.running = False
        self.pending_kind = ""
        self.lock = threading.Lock()
        # 任务结束后由上层刷新磁盘/冷库事件
        self.on_task_done: Callable[[str, int, bool], None] | None = None
        # 每次任务成功后的回调（补翻译、热重载插件）
        self.on_task_success: dict[str, Callable[[], None]] = {}

    # ---- 互斥 --------------------------------------------------------
    def reserve(self, kind: str) -> bool:
        with self.lock:
            if self.running:
                return False
            self.running = True
            self.pending_kind = kind
        self.hub.push_event("task_state", {"running": True, "cold_mode": self._cold_mode()})
        return True

    def release(self) -> None:
        with self.lock:
            self.proc = None
            self.running = False
            self.pending_kind = ""

    def is_busy(self) -> bool:
        with self.lock:
            return self.running

    # ---- 对外入口 ----------------------------------------------------
    def run_sync(
        self,
        args: list[str],
        kind: str,
        on_success: Callable[[], None] | None = None,
    ) -> dict:
        if not self.reserve(kind):
            return {"ok": False, "error": "当前有后台任务正在运行，请稍候"}
        if on_success:
            self.on_task_success[kind] = on_success
        self._launch([sys.executable, "-u", str(self.paths.sync_script), *args], kind)
        return {"ok": True}

    def run_sync_reserved(
        self,
        args: list[str],
        kind: str,
        on_success: Callable[[], None] | None = None,
    ) -> None:
        """调用方已经 reserve() 过时使用。"""
        if on_success:
            self.on_task_success[kind] = on_success
        self._launch([sys.executable, "-u", str(self.paths.sync_script), *args], kind)

    # ---- 内部 --------------------------------------------------------
    def _launch(self, cmd: list[str], kind: str) -> None:
        self.hub.push_log(f"> {' '.join(cmd)}")

        def worker() -> None:
            rc = 0
            was_stopped = False
            try:
                env = os.environ.copy()
                env["PYTHONIOENCODING"] = "utf-8"
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(self.paths.tools_dir),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=env,
                    start_new_session=True,
                )
                with self.lock:
                    self.proc = proc
                assert proc.stdout is not None
                batch: list[str] = []
                last_flush = time.monotonic()
                for line in proc.stdout:
                    batch.append(line.rstrip("\r\n"))
                    now = time.monotonic()
                    if len(batch) >= LOG_FLUSH_LINES or (now - last_flush) >= LOG_FLUSH_INTERVAL:
                        self.hub.push_log(batch)
                        batch = []
                        last_flush = now
                if batch:
                    self.hub.push_log(batch)
                rc = proc.wait()
            except Exception as exc:
                rc = -1
                self.hub.push_log(f"[ERROR] {exc}")
            finally:
                with self.lock:
                    was_stopped = self.proc is None
                finished_kind = self.pending_kind or kind
                self.release()

                if not was_stopped and rc == 0:
                    callback = self.on_task_success.pop(finished_kind, None)
                    if callback:
                        try:
                            callback()
                        except Exception as exc:  # pragma: no cover
                            self.hub.push_log(f"[WARN] 任务后处理失败: {exc}")

                self.hub.push_event("task_done", {
                    "rc": rc,
                    "was_stopped": was_stopped,
                    "kind": finished_kind,
                    "cold_mode": self._cold_mode(),
                })
                if self.on_task_done:
                    try:
                        self.on_task_done(finished_kind, rc, was_stopped)
                    except Exception:  # pragma: no cover
                        pass

        threading.Thread(target=contextvars.copy_context().run, args=(worker,), daemon=True).start()

    def stop(self) -> None:
        with self.lock:
            proc = self.proc
            self.proc = None
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass


def send_srcds_command(
    command: str,
    target_session: str = "",
    skip_names: tuple[str, ...] = ("l4d2_helper", "l4d2_web"),
) -> list[str]:
    """向指定 screen 会话发送控制台指令（如 sm_od_reload 或 changelevel <map>）。

    若指定了 ``target_session``（例如 ``"q3"``），优先精确匹配短会话名 ``q3``；
    未指定时回退匹配含 ``l4d2`` / ``srcds`` / ``2701`` 的会话。
    """
    clean_cmd = str(command or "").replace("\r", "").replace("\n", "").strip()
    if not clean_cmd or os.name == "nt":
        return []
    target_l = str(target_session or "").strip().lower()
    sent: list[str] = []
    try:
        res = subprocess.run(["screen", "-ls"], capture_output=True, text=True, timeout=5)
        sessions: list[tuple[str, str]] = []
        for line in (res.stdout or "").splitlines():
            m = re.search(r"^\s*(\d+\.([^\s]+))", line)
            if not m:
                continue
            full_sess, short_name = m.group(1), m.group(2)
            if short_name.lower() in skip_names:
                continue
            sessions.append((full_sess, short_name))

        matched: list[str] = []
        if target_l:
            matched = [full for full, short in sessions if short.lower() == target_l]
            if not matched:
                matched = [full for full, short in sessions if target_l in short.lower()]
        else:
            matched = [
                full
                for full, short in sessions
                if any(k in short.lower() for k in ("l4d2", "srcds", "2701"))
            ]

        for full_sess in matched:
            subprocess.run(
                ["screen", "-S", full_sess, "-p", "0", "-X", "stuff", f"{clean_cmd}\r"],
                capture_output=True,
                timeout=5,
            )
            sent.append(full_sess)
    except Exception:
        pass
    return sent


def try_reload_srcds_plugin(
    target_session: str = "",
    skip_names: tuple[str, ...] = ("l4d2_helper", "l4d2_web"),
) -> list[str]:
    """在 screen 里给 srcds 会话发送 sm_od_reload，让游戏内菜单立即刷新。"""
    return send_srcds_command("sm_od_reload", target_session=target_session, skip_names=skip_names)
