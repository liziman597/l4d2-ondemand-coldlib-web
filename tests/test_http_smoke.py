# -*- coding: utf-8 -*-
"""端到端 HTTP 冒烟测试：真实起一个 HTTP 服务，验证登录/游客/权限/静态资源。

不起 srcds，不发外网请求；A2S 查询被替换成假数据。
"""

from __future__ import annotations

import http.client
import json
import threading
import unittest

import fake_env

env = fake_env.build_env()

import web_server  # noqa: E402  (从 env/ondemand_tools 加载，等价于线上部署位置)
from l4d2_web.httpapp import ThreadingHTTPServer, make_handler  # noqa: E402


class _Server:
    def __init__(self) -> None:
        self.paths = web_server.paths_for(env.tools)
        self.cfg, self.api, self.auth, self.hub, self.ingest = web_server.build_app(self.paths)
        self.cfg.cfg["left4dead2_dir"] = str(env.srv)
        self.cfg.cfg["library_root"] = str(env.lib)
        self.cfg.cfg["web_password"] = "right-pass"
        self.cfg.save()
        # 避免真实 UDP 查询
        self.api.query.get = lambda with_players=True, force=False: {
            "ok": True, "name": "Fake", "map": "c1m2_streets", "players": 3, "max_players": 8,
            "bots": 1, "players_list": [{"name": "Alice", "score": 1, "duration": 2.0}],
            "chapter": 2, "chapter_total": 4, "campaign": "死亡中心",
        }
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.paths, self.api, self.auth, self.hub))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def request(self, method: str, path: str, body: dict | None = None, cookie: str = ""):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body)
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        result = (resp.status, dict(resp.getheaders()), data)
        conn.close()
        return result


class HttpSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = _Server()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.close()

    def _login(self, payload: dict) -> tuple[int, str]:
        status, headers, _body = self.server.request("POST", "/api/login", payload)
        raw = headers.get("Set-Cookie", "")
        cookie = raw.split(";")[0] if raw else ""
        return status, cookie

    def test_login_page_and_guest_button(self) -> None:
        status, _headers, body = self.server.request("GET", "/login")
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertIn("游客模式", text)
        self.assertIn("/api/login", text)

    def test_unauthenticated_root_redirects(self) -> None:
        status, headers, _ = self.server.request("GET", "/")
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("Location"), "/login")

    def test_guest_login_and_isolation(self) -> None:
        status, cookie = self._login({"guest": True})
        self.assertEqual(status, 200)
        self.assertTrue(cookie.startswith("l4d2_session="))

        # 游客访问首页会被送到 /guest
        status, headers, _ = self.server.request("GET", "/", cookie=cookie)
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("Location"), "/guest")

        status, _headers, body = self.server.request("GET", "/guest", cookie=cookie)
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        for name in ("00-core.js", "20-coldlib.js", "30-serverinfo.js", "40-guest-shell.js"):
            self.assertIn(f"/overlay/{name}", page)
        self.assertNotIn("35-admin-shell.js", page)
        self.assertNotIn("25-oplog.js", page)

    def test_guest_rpc_allowed_and_denied(self) -> None:
        _status, cookie = self._login({"guest": True})

        def rpc(method, args):
            return self.server.request("POST", "/api/rpc", {"method": method, "args": args}, cookie)

        status, _h, body = rpc("list_cold_campaigns", [])
        self.assertEqual(status, 200)
        self.assertIn("campaigns", json.loads(body))

        status, _h, body = rpc("get_server_info", [True])
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["name"], "Fake")

        for method, args in (
            ("delete_cold_campaigns", [["x"]]),
            ("ingest_addons_maps", []),
            ("get_op_logs", []),
            ("save_paths", ["/x", "", "", ""]),
        ):
            status, _h, body = rpc(method, args)
            self.assertEqual(status, 403, method)
            self.assertIn("guest_forbidden", json.loads(body)["error"])

        status, _h, _body = rpc("no_such_method", [])
        self.assertEqual(status, 400)

    def test_guest_cannot_read_logs_or_report(self) -> None:
        _status, cookie = self._login({"guest": True})
        status, _h, _b = self.server.request("GET", "/api/events", cookie=cookie)
        self.assertEqual(status, 403)
        status, _h, _b = self.server.request("GET", "/report", cookie=cookie)
        self.assertEqual(status, 403)

    def test_admin_login_and_page_injection(self) -> None:
        status, cookie = self._login({"password": "wrong"})
        self.assertEqual(status, 401)

        status, cookie = self._login({"password": "right-pass"})
        self.assertEqual(status, 200)

        status, _headers, body = self.server.request("GET", "/", cookie=cookie)
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn("/overlay/overlay.css", page)
        for name in ("00-core.js", "10-diskbar.js", "20-coldlib.js", "25-oplog.js",
                     "30-serverinfo.js", "35-admin-shell.js"):
            self.assertIn(f"/overlay/{name}", page)

        status, _h, body = self.server.request(
            "POST", "/api/rpc", {"method": "get_initial_state", "args": []}, cookie
        )
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["role"], "admin")
        self.assertNotIn("web_password", data["cfg"])
        self.assertIn("cold_campaigns", data)
        self.assertIn("server_info", data)

    def test_overlay_static_and_traversal(self) -> None:
        _status, cookie = self._login({"guest": True})
        status, _h, body = self.server.request("GET", "/overlay/overlay.css", cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn(b"cold-view-pane", body)

        for path in ("/overlay/../config.json", "/overlay/unknown.js", "/overlay/../l4d2_web/config.py"):
            status, _h, _b = self.server.request("GET", path, cookie=cookie)
            self.assertEqual(status, 404, path)

    def test_vendor_assets_served(self) -> None:
        _status, cookie = self._login({"guest": True})
        status, headers, _b = self.server.request("GET", "/styles.css", cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn("text/css", headers.get("Content-Type", ""))
        status, headers, _b = self.server.request("GET", "/app.js", cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers.get("Content-Type", ""))

    def test_logout_clears_cookie(self) -> None:
        _status, cookie = self._login({"guest": True})
        status, headers, _b = self.server.request("POST", "/api/logout", {}, cookie)
        self.assertEqual(status, 200)
        self.assertIn("Max-Age=0", headers.get("Set-Cookie", ""))


if __name__ == "__main__":
    unittest.main()
