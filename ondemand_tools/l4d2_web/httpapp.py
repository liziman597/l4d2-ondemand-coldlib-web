# -*- coding: utf-8 -*-
"""HTTP 层：路由、静态资源、登录、SSE、RPC。

刻意保持很薄：只做"取请求 → 定角色 → 调 WebApi.dispatch → 写响应"，
不含任何业务逻辑，所以加功能不需要改这里。
"""

from __future__ import annotations

import http.server
import json
import queue
import socketserver
import urllib.parse
from pathlib import Path

from .auth import COOKIE_NAME, ROLE_ADMIN, ROLE_GUEST, AuthStore
from .config import GUEST_SCRIPTS, OVERLAY_SCRIPTS, Paths
from .events import EventHub
from .oplog import reset_operator_ip, set_operator_ip
from .rpc import RpcError, WebApi

STATIC_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
}

ALLOWED_OVERLAY_FILES = frozenset(
    list(OVERLAY_SCRIPTS) + list(GUEST_SCRIPTS) + ["overlay.css"]
)

LOGIN_FALLBACK_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><title>L4D2 控制台</title></head>
<body style="font-family:sans-serif;background:#141416;color:#f2efe9">
<h3>L4D2 远程控制台</h3>
<p>登录页文件缺失：ui/login.html。请检查部署是否完整。</p>
</body></html>"""


def build_overlay_head() -> str:
    return '<link rel="stylesheet" href="/overlay/overlay.css">\n'


def build_overlay_scripts(scripts: tuple[str, ...]) -> str:
    return "\n".join(f'<script src="/overlay/{name}"></script>' for name in scripts)


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_handler(paths: Paths, api: WebApi, auth: AuthStore, hub: EventHub):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "L4D2Web/2.0"

        # ---- 基础工具 ------------------------------------------------
        def log_message(self, fmt, *args) -> None:  # 静默访问日志
            pass

        def _client_ip(self) -> str:
            peer = ""
            if isinstance(self.client_address, tuple) and self.client_address:
                peer = str(self.client_address[0] or "").strip()
            if peer.startswith("::ffff:"):
                peer = peer[7:]
            # 仅当直连来自本机反向代理时，采信 X-Forwarded-For / X-Real-IP
            if peer in ("127.0.0.1", "::1", "localhost"):
                xff = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
                if xff:
                    return xff[7:] if xff.startswith("::ffff:") else xff
                xri = (self.headers.get("X-Real-IP") or "").strip()
                if xri:
                    return xri[7:] if xri.startswith("::ffff:") else xri
            return peer or "unknown"

        def _role(self) -> str | None:
            return auth.role_of_request(self.headers)

        def _send_json(self, code: int, obj: dict, extra_headers: dict[str, str] | None = None) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for key, value in (extra_headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, code: int, body: bytes, ctype: str, cache: str = "no-cache") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            self.wfile.write(body)

        def _redirect(self, location: str) -> None:
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _read_json_body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError:
                length = 0
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

        # ---- GET -----------------------------------------------------
        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == "/login":
                self._serve_login()
                return

            role = self._role()
            if role is None:
                if path.startswith("/api/"):
                    self._send_json(401, {"ok": False, "error": "unauthorized"})
                else:
                    self._redirect("/login")
                return

            if path == "/guest":
                self._serve_guest_page()
                return

            if path == "/api/events":
                self._serve_sse(role)
                return

            if path == "/report":
                if role != ROLE_ADMIN:
                    self._send_json(403, {"ok": False, "error": "forbidden"})
                    return
                report = api.get_sync_report()
                body = report.get("content", "暂无同步报告，请先执行一次建库/重建索引。")
                self._send_bytes(200, str(body).encode("utf-8"), "text/plain; charset=utf-8")
                return

            if path in ("/", "/index.html"):
                if role == ROLE_GUEST:
                    self._redirect("/guest")
                    return
                self._serve_admin_page()
                return

            if path.startswith("/overlay/"):
                self._serve_overlay(path[len("/overlay/"):])
                return

            if path in ("/styles.css", "/app.js"):
                self._serve_vendor_asset(path.lstrip("/"))
                return

            self.send_error(404)

        # ---- POST ----------------------------------------------------
        def do_POST(self) -> None:
            ip_tok = set_operator_ip(self._client_ip())
            try:
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path

                if path == "/api/login":
                    self._handle_login()
                    return

                role = self._role()
                if role is None:
                    self._send_json(401, {"ok": False, "error": "unauthorized"})
                    return

                if path == "/api/logout":
                    token = self._cookie_token()
                    if token:
                        auth.revoke(token)
                    self._send_json(200, {"ok": True}, {"Set-Cookie": f"{COOKIE_NAME}=; Path=/; Max-Age=0"})
                    return

                if path != "/api/rpc":
                    self.send_error(404)
                    return

                body = self._read_json_body()
                method = str(body.get("method") or "")
                args = body.get("args") or []
                if not isinstance(args, list):
                    args = []
                try:
                    result = api.dispatch(method, args, role)
                except RpcError as exc:
                    self._send_json(exc.status, {"ok": False, "error": str(exc)})
                    return
                except TypeError as exc:
                    self._send_json(400, {"ok": False, "error": f"bad_args:{exc}"})
                    return
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                    return
                self._send_json(200, result if isinstance(result, dict) else {"result": result})
            finally:
                reset_operator_ip(ip_tok)

        # ---- 登录 ----------------------------------------------------
        def _cookie_token(self) -> str:
            import http.cookies

            raw = self.headers.get("Cookie", "") or ""
            jar = http.cookies.SimpleCookie()
            try:
                jar.load(raw)
            except Exception:
                return ""
            return jar[COOKIE_NAME].value if COOKIE_NAME in jar else ""

        def _handle_login(self) -> None:
            body = self._read_json_body()
            guest = bool(body.get("guest"))
            if guest:
                token = auth.issue(ROLE_GUEST)
                self._send_json(
                    200,
                    {"ok": True, "role": ROLE_GUEST},
                    {"Set-Cookie": f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax"},
                )
                return

            password = str(body.get("password") or "")
            if not auth.verify_password(password):
                self._send_json(401, {"ok": False, "error": "invalid_password"})
                return
            token = auth.issue(ROLE_ADMIN)
            self._send_json(
                200,
                {"ok": True, "role": ROLE_ADMIN},
                {"Set-Cookie": f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax"},
            )

        # ---- SSE -----------------------------------------------------
        def _serve_sse(self, role: str) -> None:
            if role != ROLE_ADMIN:
                # 游客不允许看实时日志
                self._send_json(403, {"ok": False, "error": "forbidden"})
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = hub.register()
            try:
                while True:
                    try:
                        msg = q.get(timeout=15.0)
                        chunk = f"data: {msg}\n\n".encode("utf-8")
                    except queue.Empty:
                        chunk = b": ping\n\n"
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except Exception:
                pass
            finally:
                hub.unregister(q)

        # ---- 页面 ----------------------------------------------------
        def _serve_login(self) -> None:
            html = ""
            if paths.login_html.is_file():
                try:
                    html = paths.login_html.read_text(encoding="utf-8")
                except OSError:
                    html = ""
            self._send_bytes(200, (html or LOGIN_FALLBACK_HTML).encode("utf-8"), STATIC_TYPES[".html"])

        def _serve_admin_page(self) -> None:
            index = paths.ui_dir / "index.html"
            if not index.is_file():
                self._send_bytes(500, b"ui/index.html missing", "text/plain; charset=utf-8")
                return
            html = index.read_text(encoding="utf-8")
            head = build_overlay_head()
            scripts = build_overlay_scripts(OVERLAY_SCRIPTS)
            html = html.replace("</head>", head + "</head>", 1)
            html = html.replace("</body>", scripts + "\n</body>", 1)
            self._send_bytes(200, html.encode("utf-8"), STATIC_TYPES[".html"])

        def _serve_guest_page(self) -> None:
            page = paths.guest_html
            if not page.is_file():
                self._send_bytes(500, b"ui/guest.html missing", "text/plain; charset=utf-8")
                return
            html = page.read_text(encoding="utf-8")
            scripts = build_overlay_scripts(GUEST_SCRIPTS)
            html = html.replace("</body>", scripts + "\n</body>", 1)
            self._send_bytes(200, html.encode("utf-8"), STATIC_TYPES[".html"])

        def _serve_overlay(self, name: str) -> None:
            clean = urllib.parse.unquote(name).split("?")[0]
            if clean not in ALLOWED_OVERLAY_FILES:
                self.send_error(404)
                return
            fp = paths.overlay_dir / clean
            if not fp.is_file():
                self.send_error(404)
                return
            ctype = STATIC_TYPES.get(Path(clean).suffix, "application/octet-stream")
            self._send_bytes(200, fp.read_bytes(), ctype)

        def _serve_vendor_asset(self, rel: str) -> None:
            fp = paths.ui_dir / rel
            if not fp.is_file():
                self.send_error(404)
                return
            ctype = STATIC_TYPES.get(Path(rel).suffix, "application/octet-stream")
            self._send_bytes(200, fp.read_bytes(), ctype)

    return Handler
