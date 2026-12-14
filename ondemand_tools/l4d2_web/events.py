# -*- coding: utf-8 -*-
"""Server-Sent Events 事件总线。

浏览器端通过 ``/api/events`` 建立一条长连接；后端所有模块只调用
:meth:`EventHub.push_event` / :meth:`EventHub.push_log`，不关心有几个客户端。
"""

from __future__ import annotations

import json
import queue
import threading

MAX_RECENT_LOGS = 400
MAX_RECENT_LOG_REPLAY = 120
QUEUE_MAXSIZE = 500


class EventHub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queues: list[queue.Queue[str]] = []
        self._recent_logs: list[str] = []

    def push_event(self, event_name: str, payload: dict) -> None:
        msg = json.dumps({"event": event_name, "payload": payload}, ensure_ascii=False)
        with self._lock:
            dead: list[queue.Queue[str]] = []
            for q in self._queues:
                try:
                    q.put_nowait(msg)
                except Exception:
                    dead.append(q)
            for d in dead:
                if d in self._queues:
                    self._queues.remove(d)

    def push_log(self, lines: list[str] | str) -> None:
        items = [lines] if isinstance(lines, str) else list(lines)
        if not items:
            return
        with self._lock:
            self._recent_logs.extend(items)
            if len(self._recent_logs) > MAX_RECENT_LOGS:
                self._recent_logs = self._recent_logs[-MAX_RECENT_LOGS:]
        self.push_event("log", {"lines": items})

    def register(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=QUEUE_MAXSIZE)
        with self._lock:
            if self._recent_logs:
                replay = list(self._recent_logs[-MAX_RECENT_LOG_REPLAY:])
                q.put_nowait(
                    json.dumps({"event": "log", "payload": {"lines": replay}}, ensure_ascii=False)
                )
            self._queues.append(q)
        return q

    def unregister(self, q: queue.Queue[str]) -> None:
        with self._lock:
            if q in self._queues:
                self._queues.remove(q)

    @property
    def client_count(self) -> int:
        with self._lock:
            return len(self._queues)
