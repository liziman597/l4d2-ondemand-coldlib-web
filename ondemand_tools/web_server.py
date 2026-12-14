#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L4D2 冷库 Web 控制台启动入口。

后端逻辑在 ``l4d2_web`` 包里（一个功能一个文件）；本文件只负责装配与启动。
``config.json`` 与上游桌面版保持同名同目录，路径键也兼容，可平滑迁移。

用法::

    python3 web_server.py --port 8765
    python3 web_server.py --password "新密码"      # 覆盖并写入 config.json
    python3 web_server.py --selftest               # 只检查配置与依赖，不监听端口
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import steam_auth  # noqa: E402  (必须在 sys.path 就绪后导入)
import sync_workshop_maps as sync_mod  # noqa: E402

from l4d2_web import coldlib, mapindex, phrases, translations  # noqa: E402
from l4d2_web import __version__ as VERSION  # noqa: E402
from l4d2_web.auth import AuthStore  # noqa: E402
from l4d2_web.config import RuntimeConfig, paths_for  # noqa: E402
from l4d2_web.events import EventHub  # noqa: E402
from l4d2_web.httpapp import ThreadingHTTPServer, make_handler  # noqa: E402
from l4d2_web.ingest import IngestService  # noqa: E402
from l4d2_web.mapindex import MapIndex  # noqa: E402
from l4d2_web.oplog import OpLog  # noqa: E402
from l4d2_web.rpc import GUEST_ALLOWED, WebApi  # noqa: E402
from l4d2_web.tasks import TaskRunner  # noqa: E402


def build_app(paths, cli_password: str = ""):
    """装配所有服务，返回 (cfg, api, auth, hub, ingest)。测试也复用这个函数。"""
    for module in (phrases, coldlib, mapindex, translations):
        module.bind_sync_module(sync_mod)

    cfg = RuntimeConfig(paths, cli_password=cli_password)
    hub = EventHub()
    oplog = OpLog(paths.op_log_path, hub)
    auth = AuthStore(lambda: cfg.web_password)
    tasks = TaskRunner(paths, hub, cfg.is_cold_mode)
    ingest = IngestService(cfg, hub, oplog, tasks, sync_mod)
    map_index = MapIndex(cfg.left4dead2_dir)
    api = WebApi(
        cfg=cfg,
        paths=paths,
        hub=hub,
        oplog=oplog,
        tasks=tasks,
        ingest=ingest,
        map_index=map_index,
        sync_mod=sync_mod,
        steam_mod=steam_auth,
    )
    return cfg, api, auth, hub, ingest


def selftest(cfg: RuntimeConfig, api: WebApi) -> int:
    print("[selftest] 配置与目录检查")
    ok = True
    srv = cfg.left4dead2_dir
    lib = cfg.library_root
    for label, path, need in (
        ("left4dead2_dir", srv, True),
        ("library_root", lib, True),
    ):
        if path and Path(path).is_dir():
            print(f"  [OK]   {label} = {path}")
        else:
            print(f"  [缺失] {label} = {path!r}  —— 请在网页设置里填写")
            ok = ok and not need

    print(f"  配置文件    = {cfg.paths.config_path}")
    if srv:
        for rel in ("addons", "addons/sourcemod/data/ondemand_maps"):
            p = Path(srv) / rel
            print(f"  [{'OK' if p.is_dir() else '缺失'}] {rel}")
    if lib:
        for rel in ("_manual_cache", "_workshop_cache", "_empty"):
            p = Path(lib) / rel
            print(f"  [{'OK' if p.is_dir() else '缺失'}] {rel}")

    print("[selftest] 自动收纳参数")
    print(f"  静默窗口 = {int(cfg.settle_seconds)} 秒")
    print(f"  扫描间隔 = {cfg.scan_interval:.0f} 秒")
    print(f"  接受压缩包 = {bool(cfg.cfg.get('ingest_accept_archives', True))}")

    # ---- 挂载守护进程 ------------------------------------------------
    print("[selftest] 挂载守护进程（junction_helper）")
    helper = coldlib.helper_status(srv)
    if helper.get("online"):
        print(f"  [在线] 心跳 {helper.get('age_seconds')} 秒前，文件 {helper.get('path')}")
    else:
        print(f"  [离线] {helper.get('reason')}")
        print(f"         心跳文件：{helper.get('path')}")
        if helper.get("raw"):
            print(f"         原始内容：{helper.get('raw')!r}")
        print("         启动命令：screen -dmS l4d2_helper python3 junction_helper.py --follow-srcds")
        ok = False

    # ---- A2S ---------------------------------------------------------
    print("[selftest] A2S 服务器查询")
    from l4d2_web.serverquery import probe_host, read_udp_bind_addresses

    port = cfg.query_port
    binds = read_udp_bind_addresses(port)
    print(f"  配置地址   = {cfg.query_host}:{port}")
    print(f"  内核里绑定该 UDP 端口的地址 = {binds or '（没找到，端口可能没在监听）'}")
    candidates = api.query.candidates()
    print(f"  将依次尝试 = {candidates}")
    winner = ""
    for host in candidates:
        res = probe_host(host, port, timeout=1.0)
        if res["ok"]:
            winner = host
            print(f"  [成功] {host}:{port} → {res['name']} | 地图 {res['map']} | "
                  f"{res['players']}/{res['max_players']} 人 | {res['elapsed_ms']}ms")
            break
        print(f"  [失败] {host}:{port} → {res['error']} | 首包={res['raw_hex'] or '（无回包）'}")
    if winner:
        if cfg.query_host not in (winner, "auto"):
            print(f"  建议：把 config.json 的 server_query_host 改成 {winner}，或改成 auto")
        match = api.map_index.describe(api.query.get(with_players=False, force=True).get("map", ""))
        print(f"  关卡解析   = {match}")
    else:
        print("  排查顺序：")
        print("    1) ss -ulnp | grep " + str(port) + "   看 srcds 到底监听在哪个地址")
        print("    2) 若监听在 0.0.0.0 → 127.0.0.1 应该可用；若监听在 127.0.1.1 → 必须用 127.0.1.1")
        print("    3) 若上面两者都失败，检查是否有防火墙/容器网络隔离: sudo iptables -L -n | grep " + str(port))
        print("    4) 也可以把 server_query_host 设为 auto，让程序每次从 /proc/net/udp 自动取地址")
        ok = False

    # ---- 翻译 --------------------------------------------------------
    print("[selftest] 翻译文件（决定网页与游戏内显示名）")
    stats = api.translations.stats()
    for item in stats["files"]:
        mark = "OK  " if item["exists"] else "缺失"
        print(f"  [{mark}] {item['path']}  词条={item['entries']}  修改={item['mtime_str']}")
    print("  说明：战役名主文件 = missions.phrases.txt（chi/ 优先），章节名主文件 = maps.phrases.txt")
    print("        网页「改名」会写 chi/missions.phrases.txt 并同步 ondemand_maps.cfg；")
    print("        手动改文件后点「重读翻译」立即生效，点「重建索引」让游戏内菜单也更新。")

    campaigns = api.list_cold_campaigns()
    print(f"[selftest] 冷库战役数 = {len(campaigns.get('campaigns') or [])}，"
          f"当前挂载 = {campaigns.get('mounted_key') or '_empty'} "
          f"({campaigns.get('mounted_display') or '无'})")
    print(f"[selftest] 游客白名单 = {sorted(GUEST_ALLOWED)}")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="L4D2 冷库/工坊/服务器信息 Web 控制台")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="监听地址 (默认 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="监听端口 (默认 8765)")
    parser.add_argument("--password", type=str, default="", help="设置/覆盖网页登录密码")
    parser.add_argument("--selftest", action="store_true", help="只做自检，不监听端口")
    args = parser.parse_args()

    paths = paths_for(TOOLS_DIR)
    cfg, api, auth, hub, ingest = build_app(paths, cli_password=args.password)

    if args.selftest:
        return selftest(cfg, api)

    server = ThreadingHTTPServer((args.host, args.port), make_handler(paths, api, auth, hub))
    ingest.start()

    print("======================================================================", flush=True)
    print(f"  L4D2 冷库 / 工坊 / 服务器信息 Web 控制台 v{VERSION} 已启动", flush=True)
    print(f"  访问地址: http://<你的服务器公网IP>:{args.port}", flush=True)
    print(f"  登录密码: {cfg.web_password}", flush=True)
    print(f"  游客入口: http://<IP>:{args.port}/guest （免密，只读）", flush=True)
    print(f"  自动收纳: 静默 {int(cfg.settle_seconds)} 秒 + 句柄检测 + VPK 结构校验", flush=True)
    print(f"  A2S 查询: {cfg.query_host}:{cfg.query_port}", flush=True)
    print(f"  换图会话: {cfg.srcds_session}（config.json 的 srcds_screen_session）", flush=True)
    print("======================================================================", flush=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭 Web 控制台...", flush=True)
    finally:
        ingest.stop()
        api.tasks.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
