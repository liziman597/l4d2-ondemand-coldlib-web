# -*- coding: utf-8 -*-
"""会话与权限。

两种角色：

* ``admin`` —— 密码登录，可执行全部操作。
* ``guest`` —— 免密进入，只允许只读查看（权限表在 rpc.GUEST_ALLOWED）。

token 只放内存（重启后失效），与原来行为一致。
"""

from __future__ import annotations

import base64
import hmac
import http.cookies
import secrets
import threading
import time

ROLE_ADMIN = "admin"
ROLE_GUEST = "guest"
ROLES = (ROLE_ADMIN, ROLE_GUEST)

TOKEN_TTL = 7 * 86400
COOKIE_NAME = "l4d2_session"


class AuthStore:
    def __init__(self, password_provider) -> None:
        # password_provider: () -> str，避免复制一份密码到内存快照
        self._password_provider = password_provider
        self._lock = threading.Lock()
        self._tokens: dict[str, tuple[float, str]] = {}

    # ---- 密码 --------------------------------------------------------
    @property
    def password(self) -> str:
        return str(self._password_provider() or "")

    def verify_password(self, candidate: str) -> bool:
        expected = self.password
        if not expected:
            return True
        return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))

    # ---- token -------------------------------------------------------
    def issue(self, role: str) -> str:
        role = role if role in ROLES else ROLE_GUEST
        tok = secrets.token_hex(24)
        with self._lock:
            self._prune_locked()
            self._tokens[tok] = (time.time() + TOKEN_TTL, role)
        return tok

    def revoke(self, tok: str) -> None:
        with self._lock:
            self._tokens.pop(tok, None)

    def role_for(self, tok: str) -> str | None:
        if not tok:
            return None
        with self._lock:
            item = self._tokens.get(tok)
            if not item:
                return None
            expiry, role = item
            if expiry > time.time():
                return role
            self._tokens.pop(tok, None)
            return None

    def _prune_locked(self) -> None:
        now = time.time()
        for tok in [t for t, (exp, _) in self._tokens.items() if exp <= now]:
            self._tokens.pop(tok, None)

    # ---- 请求解析 ----------------------------------------------------
    def role_of_request(self, headers) -> str | None:
        """根据 Cookie 或 HTTP Basic 头判断角色；失败返回 None。"""
        raw_cookie = headers.get("Cookie", "") or ""
        if raw_cookie:
            jar = http.cookies.SimpleCookie()
            try:
                jar.load(raw_cookie)
                if COOKIE_NAME in jar:
                    role = self.role_for(jar[COOKIE_NAME].value)
                    if role:
                        return role
            except Exception:
                pass
        auth_hdr = headers.get("Authorization", "") or ""
        if auth_hdr.startswith("Basic "):
            try:
                decoded = base64.b64decode(auth_hdr[6:]).decode("utf-8", errors="replace")
                pw = decoded.split(":", 1)[1] if ":" in decoded else decoded
                if self.verify_password(pw):
                    return ROLE_ADMIN
            except Exception:
                pass
        return None
