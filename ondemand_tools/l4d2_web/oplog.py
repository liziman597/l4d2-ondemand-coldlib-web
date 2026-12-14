# -*- coding: utf-8 -*-
"""操作审计日志（持久化到 web_operations.log）。

只记录"谁（操作人IP）对冷库做了什么"：收纳、删除、改名、翻译同步、退订清理、设置变更。
游客无权读取。
"""

from __future__ import annotations

import contextvars
import threading
from datetime import datetime
from pathlib import Path

from .events import EventHub

MAX_LINES = 1000
KEEP_LINES = 800

_OPERATOR_IP: contextvars.ContextVar[str] = contextvars.ContextVar("l4d2_operator_ip", default="system")


def set_operator_ip(ip: str) -> contextvars.Token:
    clean = str(ip or "").strip() or "system"
    return _OPERATOR_IP.set(clean)


def reset_operator_ip(token: contextvars.Token) -> None:
    try:
        _OPERATOR_IP.reset(token)
    except Exception:
        pass


def get_operator_ip() -> str:
    return _OPERATOR_IP.get() or "system"


class OpLog:
    def __init__(self, path: Path, hub: EventHub) -> None:
        self.path = Path(path)
        self.hub = hub
        self._lock = threading.Lock()

    def record(self, category: str, message: str, ip: str | None = None) -> None:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        op_ip = str(ip).strip() if ip else get_operator_ip()
        line = f"[{ts}] [{op_ip}] [{category}] {message}"
        with self._lock:
            try:
                with self.path.open("a", encoding="utf-8") as fp:
                    fp.write(line + "\n")
                lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
                if len(lines) > MAX_LINES:
                    self.path.write_text("\n".join(lines[-KEEP_LINES:]) + "\n", encoding="utf-8")
            except Exception:
                pass
        self.hub.push_log(line)
        self.hub.push_event("op_log", {"line": line})

    def read(self, limit: int = 200) -> dict:
        if not self.path.is_file():
            return {"ok": True, "lines": [], "path": str(self.path)}
        try:
            all_lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
            return {"ok": True, "lines": all_lines[-limit:], "path": str(self.path)}
        except Exception as exc:  # pragma: no cover - 极端 IO 故障
            return {"ok": False, "error": str(exc), "lines": []}

    def clear(self) -> dict:
        with self._lock:
            try:
                self.path.write_text("", encoding="utf-8")
            except Exception:
                pass
        return {"ok": True, "lines": []}
