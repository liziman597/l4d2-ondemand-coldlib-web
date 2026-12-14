#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L4D2 On-Demand Map Loader — Instant Mount Helper (Linux symlink / Windows junction).

Watches ``addons/sourcemod/data/ondemand_maps/req.txt`` and atomically repoints
``addons/workshop`` between ``<library>/_empty`` and ``<library>/<campaign>``.

* Linux  : ``addons/workshop`` is a relative-to-absolute symlink, swapped with ``os.symlink``。
* Windows: 保留上游的 NTFS Junction（``mklink /J``）实现。

IPC 协议（与 ``l4d2_ondemand_maps.sp`` 一致，不要随意改动）::

    req.txt   : "<VERB>|<key>|<req_id>"
    res.txt   : "OK|<req_id>|<payload>" 或 "ERR|<req_id>|<reason>"
    mounted.txt: 当前挂载的战役 key（空行 = 官方图/未挂载）
    heartbeat.txt: "<epoch_seconds>|<0|1>"，每 2 秒写一次

VERB: PING / LOAD / UNLOAD
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

VALID_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
HEARTBEAT_INTERVAL = 2.0
POLL_INTERVAL = 0.12

IS_WINDOWS = os.name == "nt"
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
ERROR_ALREADY_EXISTS = 183


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Single instance guard
# ---------------------------------------------------------------------------
def _acquire_lock(ipc_dir: Path):
    """返回一个"锁句柄"（Windows: mutex handle；POSIX: flock file），失败返回 None。"""
    if IS_WINDOWS:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Local\\L4D2_OnDemand_JunctionHelper")
        if not handle:
            return None
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return None
        return ("mutex", handle)

    import fcntl

    lock_path = ipc_dir / "helper.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "w", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    fh.write(str(os.getpid()))
    fh.flush()
    return ("fd", fh)


def _release_lock(handle) -> None:
    if not handle:
        return
    kind, obj = handle
    try:
        if kind == "mutex":
            import ctypes

            ctypes.windll.kernel32.CloseHandle(obj)
        else:
            import fcntl

            fcntl.flock(obj.fileno(), fcntl.LOCK_UN)
            obj.close()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Platform primitives
# ---------------------------------------------------------------------------
def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def is_reparse_point(path: Path) -> bool:
    if not os.path.lexists(path):
        return False
    if not IS_WINDOWS:
        return Path(path).is_symlink()
    import ctypes

    attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
    if attrs == 0xFFFFFFFF:
        return False
    return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)


def is_process_running(image_name: str = "srcds.exe") -> bool:
    """srcds 进程是否在跑；Windows 用 tasklist，Linux 扫 /proc。异常时按"在跑"处理（更保守）。"""
    try:
        if not IS_WINDOWS:
            pattern = image_name if "srcds" in image_name.lower() else "srcds_linux"
            if "srcds.exe" in pattern.lower():
                pattern = "srcds_linux"
            proc_root = "/proc"
            if not os.path.isdir(proc_root):
                return False
            for pid in os.listdir(proc_root):
                if not pid.isdigit():
                    continue
                try:
                    with open(f"{proc_root}/{pid}/cmdline", "rb") as fh:
                        cmdline = fh.read().replace(b"\x00", b" ").decode("utf-8", errors="replace")
                except OSError:
                    continue
                if pattern.lower() in cmdline.lower():
                    return True
            return False

        res = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/NH"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return image_name.lower() in res.stdout.lower()
    except Exception:
        return True  # fail-safe: assume running


def repoint_junction(junction_path: Path, target_dir: Path) -> tuple[bool, str]:
    """把 addons/workshop 指向 target_dir。返回 (成功, 错误原因)。"""
    if not Path(target_dir).is_dir():
        return False, f"target_not_found:{Path(target_dir).name}"

    if not IS_WINDOWS:
        link = Path(junction_path)
        try:
            if os.path.lexists(link):
                if link.is_symlink():
                    link.unlink()
                elif link.is_dir() and not any(link.iterdir()):
                    link.rmdir()
                else:
                    return False, "workshop_is_real_dir_not_symlink"
            link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(Path(target_dir).resolve(), link)
            return True, ""
        except OSError as exc:
            return False, f"symlink_failed:{exc}"

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if os.path.lexists(junction_path):
        if not is_reparse_point(junction_path):
            if junction_path.is_dir() and not any(junction_path.iterdir()):
                try:
                    junction_path.rmdir()
                except OSError as exc:
                    return False, f"rmdir_empty_failed:{exc}"
            else:
                return False, "workshop_is_real_dir_not_junction"
        else:
            rm = subprocess.run(
                ["cmd", "/c", "rmdir", str(junction_path)],
                capture_output=True, text=True, timeout=10, creationflags=flags,
            )
            if rm.returncode != 0 and os.path.lexists(junction_path):
                err = (rm.stderr or rm.stdout or "").strip()
                return False, f"rmdir_failed:{err}"

    mk = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction_path), str(target_dir)],
        capture_output=True, text=True, timeout=10, creationflags=flags,
    )
    if mk.returncode != 0:
        err = (mk.stderr or mk.stdout or "").strip()
        return False, f"mklink_failed:{err}"
    return True, ""


def load_config() -> dict:
    cfg_path = Path(__file__).resolve().parent / "config.json"
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="L4D2 On-Demand Map Mount Helper (Linux/Windows)")
    parser.add_argument("--follow-srcds", action="store_true", help="跟随 srcds 生命周期：srcds 退出后自动卸载并退出")
    parser.add_argument("--no-mutex", action="store_true", help="禁用单实例锁（隔离测试用）")
    parser.add_argument("--ipc-dir", type=str, default="", help="覆盖 IPC 目录")
    parser.add_argument("--junction", type=str, default="", help="覆盖 addons/workshop 路径")
    parser.add_argument("--library", type=str, default="", help="覆盖冷库根目录")
    parser.add_argument("--once", action="store_true", help="只处理一个请求后退出（测试用）")
    args = parser.parse_args()

    cfg = load_config()
    srv_raw = str(cfg.get("left4dead2_dir") or "").strip()
    lib_raw = str(cfg.get("library_root") or "").strip()
    if not args.ipc_dir and not srv_raw:
        log("[ERR] config.json 里没有 left4dead2_dir，请先在网页里设置服务端目录")
        return 2
    if not args.library and not lib_raw:
        log("[ERR] config.json 里没有 library_root，请先在网页里设置冷库目录")
        return 2

    l4d2_dir = Path(srv_raw) if srv_raw else Path(".")
    ipc_dir = Path(args.ipc_dir) if args.ipc_dir else (l4d2_dir / "addons" / "sourcemod" / "data" / "ondemand_maps")
    junction_path = Path(args.junction) if args.junction else (l4d2_dir / "addons" / "workshop")
    library_root = Path(args.library) if args.library else Path(lib_raw)

    ipc_dir.mkdir(parents=True, exist_ok=True)
    library_root.mkdir(parents=True, exist_ok=True)
    empty_dir = library_root / "_empty"
    cold_marker = library_root / ".cold_mode_enabled"

    lock_handle = None
    if not args.no_mutex:
        lock_handle = _acquire_lock(ipc_dir)
        if lock_handle is None:
            log("另一个 junction_helper 实例已在运行，本次退出。")
            return 0

    req_path = ipc_dir / "req.txt"
    res_path = ipc_dir / "res.txt"
    hb_path = ipc_dir / "heartbeat.txt"
    mounted_path = ipc_dir / "mounted.txt"

    def is_cold_mode() -> bool:
        return cold_marker.is_file()

    log("=== L4D2 On-Demand Map Mount Helper ===")
    log(f"Platform : {'Windows' if IS_WINDOWS else 'Linux'} / Python {sys.version.split()[0]}")
    log(f"IPC Dir  : {ipc_dir}")
    log(f"Workshop : {junction_path}")
    log(f"Library  : {library_root}")
    log(f"Cold Mode: {'ENABLED' if is_cold_mode() else 'DISABLED (standby)'}")

    if is_cold_mode():
        empty_dir.mkdir(parents=True, exist_ok=True)
        ok, err = repoint_junction(junction_path, empty_dir)
        if ok:
            atomic_write(mounted_path, "")
            log("启动重置：workshop -> _empty（当前挂载 0 张三方图）")
        else:
            log(f"WARNING: 启动重置失败: {err}")

    last_hb = 0.0
    last_proc_check = 0.0
    start_time = time.monotonic()
    saw_srcds = False
    srcds_gone_since = 0.0
    processed = 0

    try:
        while True:
            now = time.monotonic()

            if now - last_hb >= HEARTBEAT_INTERVAL:
                try:
                    atomic_write(hb_path, f"{int(time.time())}|{1 if is_cold_mode() else 0}\n")
                except Exception as exc:
                    log(f"心跳写入失败: {exc}")
                last_hb = now

            if args.follow_srcds and (now - last_proc_check >= 5.0):
                last_proc_check = now
                running = is_process_running("srcds.exe")
                if running:
                    saw_srcds = True
                    srcds_gone_since = 0.0
                else:
                    if not saw_srcds:
                        if now - start_time > 60.0:
                            log("60 秒内没有检测到 srcds，helper 退出。")
                            break
                    else:
                        if srcds_gone_since == 0.0:
                            srcds_gone_since = now
                        elif now - srcds_gone_since >= 20.0:
                            log("srcds 已退出，重置 workshop 为 _empty 并退出 helper。")
                            if is_cold_mode():
                                empty_dir.mkdir(parents=True, exist_ok=True)
                                repoint_junction(junction_path, empty_dir)
                                atomic_write(mounted_path, "")
                            break

            if req_path.is_file():
                try:
                    raw = req_path.read_text(encoding="utf-8", errors="replace").strip()
                except Exception:
                    time.sleep(0.05)
                    continue
                if not raw:
                    time.sleep(0.05)
                    continue

                parts = raw.split("|")
                if len(parts) < 3:
                    time.sleep(0.05)
                    continue

                verb = parts[0].strip().upper()
                key = parts[1].strip()
                req_id = parts[2].strip()

                try:
                    req_path.unlink(missing_ok=True)
                except Exception:
                    pass

                t0 = time.perf_counter()
                if verb == "PING":
                    atomic_write(res_path, f"OK|{req_id}|PONG\n")
                    log(f"PING #{req_id} -> OK")
                elif not is_cold_mode():
                    atomic_write(res_path, f"ERR|{req_id}|cold_mode_disabled\n")
                    log(f"{verb} {key} (#{req_id}) -> 拒绝（冷模式未开启）")
                elif verb == "UNLOAD":
                    empty_dir.mkdir(parents=True, exist_ok=True)
                    ok, err = repoint_junction(junction_path, empty_dir)
                    ms = (time.perf_counter() - t0) * 1000.0
                    if ok:
                        atomic_write(mounted_path, "")
                        atomic_write(res_path, f"OK|{req_id}|\n")
                        log(f"UNLOAD (#{req_id}) -> _empty OK ({ms:.1f}ms)")
                    else:
                        atomic_write(res_path, f"ERR|{req_id}|{err}\n")
                        log(f"UNLOAD (#{req_id}) -> ERR ({err})")
                elif verb == "LOAD":
                    if not VALID_KEY_RE.fullmatch(key) or key.startswith(("_", ".")):
                        atomic_write(res_path, f"ERR|{req_id}|invalid_campaign_key\n")
                        log(f"LOAD {key} (#{req_id}) -> ERR (非法 key)")
                    else:
                        target_dir = library_root / key
                        vpks = [p for p in target_dir.glob("*.vpk") if p.exists()] if target_dir.is_dir() else []
                        if not vpks:
                            atomic_write(res_path, f"ERR|{req_id}|campaign_missing_vpks\n")
                            log(f"LOAD {key} (#{req_id}) -> ERR ({target_dir} 下没有 VPK)")
                        else:
                            ok, err = repoint_junction(junction_path, target_dir)
                            ms = (time.perf_counter() - t0) * 1000.0
                            if ok:
                                atomic_write(mounted_path, f"{key}\n")
                                atomic_write(res_path, f"OK|{req_id}|{key}\n")
                                log(f"LOAD {key} ({len(vpks)} VPKs, #{req_id}) -> OK ({ms:.1f}ms)")
                            else:
                                atomic_write(res_path, f"ERR|{req_id}|{err}\n")
                                log(f"LOAD {key} (#{req_id}) -> ERR ({err})")
                else:
                    atomic_write(res_path, f"ERR|{req_id}|unknown_verb\n")
                    log(f"未知指令 {verb} (#{req_id})")

                processed += 1
                if args.once and processed >= 1:
                    break

            time.sleep(POLL_INTERVAL)
    except KeyboardInterrupt:
        log("收到 Ctrl+C，退出。")
    finally:
        _release_lock(lock_handle)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
