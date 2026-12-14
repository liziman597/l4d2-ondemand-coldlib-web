# -*- coding: utf-8 -*-
"""A2S 服务器状态查询（Source 引擎标准 UDP 协议）。

不需要改 SourceMod 插件：直接向 srcds 的游戏端口发两个 UDP 包，拿到
服务器名 / 人数 / 上限 / 当前地图 / 玩家列表。单次开销 ≈ 2 个 UDP 往返，
默认 15 秒结果缓存，前端 30 秒轮询一次，对游戏性能没有可测量的影响。

协议参考：Valve "Server queries"（A2S_INFO / A2S_PLAYER）。
"""

from __future__ import annotations

import os
import socket
import struct
import threading
import time
from dataclasses import dataclass, field

REQUEST_HEADER = b"\xFF\xFF\xFF\xFF"
SINGLE_HEADER = b"\xFF\xFF\xFF\xFF"
SPLIT_HEADER = b"\xFE\xFF\xFF\xFF"
INFO_PAYLOAD = b"Source Engine Query\x00"

CACHE_TTL = 15.0
DEFAULT_TIMEOUT = 1.5


class A2SError(Exception):
    pass


@dataclass
class PlayerEntry:
    name: str
    score: int
    duration: float


@dataclass
class ServerInfo:
    ok: bool = True
    error: str = ""
    name: str = ""
    map: str = ""
    folder: str = ""
    game: str = ""
    players: int = 0
    max_players: int = 0
    bots: int = 0
    version: str = ""
    keywords: str = ""
    players_list: list[PlayerEntry] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "error": self.error,
            "name": self.name,
            "map": self.map,
            "folder": self.folder,
            "game": self.game,
            "players": self.players,
            "max_players": self.max_players,
            "bots": self.bots,
            "version": self.version,
            "keywords": self.keywords,
            "players_list": [
                {"name": p.name, "score": p.score, "duration": round(p.duration, 1)}
                for p in self.players_list
            ],
        }


# ---------------------------------------------------------------------------
# 底层收发
# ---------------------------------------------------------------------------
def _recv_packet(sock: socket.socket, deadline: float) -> bytes:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise A2SError("查询超时")
    sock.settimeout(remaining)
    data, _addr = sock.recvfrom(65535)
    return data


def _collect_payload(sock: socket.socket, addr, deadline: float) -> bytes:
    """收一个包；如果是分包（0xFFFFFFFE）就拼装成完整 payload。"""
    fragments: dict[int, bytes] = {}
    total_expected = 0
    while True:
        data = _recv_packet(sock, deadline)
        if data.startswith(SINGLE_HEADER):
            return data[4:]
        if not data.startswith(SPLIT_HEADER):
            raise A2SError("响应包头无法识别")
        # Source 分包头：4B(0xFFFFFFFE) + 4B(id) + 1B(total) + 1B(number) [+ 2B(split_size)]
        if len(data) < 10:
            raise A2SError("分包过短")
        _pid, total, number = struct.unpack_from("<iBB", data, 4)
        if number & 0x80:
            raise A2SError("服务器返回了压缩分包，暂不支持解压")
        total_expected = total
        # L4D2 (Orange Box) 每个分片均带 2 字节 split_size（总头长 12 字节）
        offset = 12 if len(data) >= 12 else 10
        chunk = data[offset:]
        if number == 0 and chunk.startswith(SINGLE_HEADER):
            chunk = chunk[4:]
        fragments[number] = chunk
        if len(fragments) >= total_expected and total_expected > 0:
            return b"".join(fragments[i] for i in range(total_expected))


def _read_cstr(data: bytes, pos: int) -> tuple[str, int]:
    end = data.find(b"\x00", pos)
    if end < 0:
        raise A2SError("字符串未结束")
    return data[pos:end].decode("utf-8", errors="replace"), end + 1


def _round_trip(host: str, port: int, payload: bytes, deadline: float) -> bytes:
    addr = (host, port)
    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(max(0.2, deadline - time.monotonic()))
        sock.sendto(payload, addr)
        return _collect_payload(sock, addr, deadline)


# ---------------------------------------------------------------------------
# A2S_INFO
# ---------------------------------------------------------------------------
def parse_info(data: bytes, timeout_left: float = 1.0) -> tuple[ServerInfo, bytes | None]:
    """解析 A2S_INFO 响应。返回 (info, challenge)；challenge 不为空时要重发。"""
    if not data:
        raise A2SError("空响应")
    kind = data[0]
    if kind == 0x41:  # 'A' challenge
        if len(data) < 5:
            raise A2SError("challenge 响应过短")
        return ServerInfo(ok=False), data[1:5]
    if kind != 0x49:  # 'I'
        raise A2SError(f"未知的 A2S_INFO 响应类型 0x{kind:02X}")

    info = ServerInfo()
    pos = 1
    _protocol, pos = data[pos], pos + 1
    info.name, pos = _read_cstr(data, pos)
    info.map, pos = _read_cstr(data, pos)
    info.folder, pos = _read_cstr(data, pos)
    info.game, pos = _read_cstr(data, pos)
    if pos + 2 > len(data):
        raise A2SError("响应被截断（appid）")
    pos += 2  # appid
    if pos + 3 > len(data):
        raise A2SError("响应被截断（人数）")
    info.players = data[pos]
    info.max_players = data[pos + 1]
    info.bots = data[pos + 2]
    pos += 3
    pos += 2  # server type + environment
    pos += 1  # visibility
    pos += 1  # vac
    info.version, pos = _read_cstr(data, pos)

    if pos < len(data):
        edf = data[pos]
        pos += 1
        if edf & 0x80 and pos + 2 <= len(data):
            pos += 2
        if edf & 0x10 and pos + 8 <= len(data):
            pos += 8
        if edf & 0x40 and pos + 2 <= len(data):
            pos += 2
            _spectator, pos = _read_cstr(data, pos)
        if edf & 0x20 and pos < len(data):
            info.keywords, pos = _read_cstr(data, pos)
        if edf & 0x01 and pos + 8 <= len(data):
            pos += 8
    return info, None


def query_info(host: str, port: int, timeout: float = DEFAULT_TIMEOUT) -> ServerInfo:
    deadline = time.monotonic() + timeout
    payload = REQUEST_HEADER + b"T" + INFO_PAYLOAD
    data = _round_trip(host, port, payload, deadline)
    info, challenge = parse_info(data)
    if challenge is not None:
        payload = REQUEST_HEADER + b"T" + INFO_PAYLOAD + challenge
        data = _round_trip(host, port, payload, deadline)
        info, challenge = parse_info(data)
        if challenge is not None:
            raise A2SError("挑战码校验失败")
    return info


# ---------------------------------------------------------------------------
# A2S_PLAYER
# ---------------------------------------------------------------------------
def parse_players(data: bytes) -> list[PlayerEntry] | None:
    """解析 A2S_PLAYER 响应；返回 None 表示这是 challenge 响应。"""
    if not data:
        raise A2SError("空响应")
    if data[0] == 0x41:
        return None
    if data[0] != 0x44:  # 'D'
        raise A2SError(f"未知的 A2S_PLAYER 响应类型 0x{data[0]:02X}")
    if len(data) < 2:
        raise A2SError("玩家列表响应过短")
    count = data[1]
    pos = 2
    entries: list[PlayerEntry] = []
    for _ in range(count):
        if pos >= len(data):
            break
        pos += 1  # index
        try:
            name, pos = _read_cstr(data, pos)
        except A2SError:
            break
        if pos + 8 > len(data):
            break
        score, duration = struct.unpack_from("<if", data, pos)
        pos += 8
        if name.strip():
            entries.append(PlayerEntry(name=name.strip(), score=int(score), duration=float(duration)))
    return entries


def query_players(host: str, port: int, timeout: float = DEFAULT_TIMEOUT) -> list[PlayerEntry]:
    deadline = time.monotonic() + timeout
    payload = REQUEST_HEADER + b"U" + struct.pack("<i", -1)
    data = _round_trip(host, port, payload, deadline)
    entries = parse_players(data)
    if entries is None:
        challenge = data[1:5]
        payload = REQUEST_HEADER + b"U" + challenge
        data = _round_trip(host, port, payload, deadline)
        entries = parse_players(data)
        if entries is None:
            raise A2SError("玩家列表挑战码校验失败")
    return entries


# ---------------------------------------------------------------------------
# 本机 UDP 监听地址探测（Linux /proc/net/udp）
# ---------------------------------------------------------------------------
def _decode_proc_addr(hex_text: str) -> str | None:
    """把 /proc/net/udp 里的地址字段转成可读 IP。

    IPv4 是 8 位十六进制、按小端存放；IPv6 是 4 组小端 32 位字。
    """
    try:
        if len(hex_text) == 8:
            return socket.inet_ntoa(bytes.fromhex(hex_text)[::-1])
        if len(hex_text) == 32:
            raw = bytes.fromhex(hex_text)
            addr = b"".join(raw[i : i + 4][::-1] for i in range(0, 16, 4))
            return socket.inet_ntop(socket.AF_INET6, addr)
    except (ValueError, OSError):
        return None
    return None


def read_udp_bind_addresses(port: int, proc_root: str = "/proc/net") -> list[str]:
    """读出本机所有绑定了指定 UDP 端口的本地地址。

    srcds 的 ``status`` 里 ``udp/ip`` 不一定是 127.0.0.1（Ubuntu 常把主机名解析成
    127.0.1.1），本函数直接从内核表里拿真实绑定地址，避免靠猜。
    """
    port = int(port)
    found: list[str] = []
    for name in ("udp", "udp6"):
        path = os.path.join(proc_root, name)
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                next(fh, None)  # 表头
                for line in fh:
                    fields = line.split()
                    if len(fields) < 2 or ":" not in fields[1]:
                        continue
                    addr_hex, port_hex = fields[1].rsplit(":", 1)
                    try:
                        if int(port_hex, 16) != port:
                            continue
                    except ValueError:
                        continue
                    decoded = _decode_proc_addr(addr_hex)
                    if decoded and decoded not in found:
                        found.append(decoded)
        except (OSError, StopIteration):
            continue
    return found


def _detect_local_ipv4() -> str:
    """通过内核路由表获取本机主出口 IPv4（纯本地查路由，不发任何数据包）。"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("1.1.1.1", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return ""


def _candidate_hosts(configured: str, port: int) -> list[str]:
    """按优先级给出要尝试的查询地址。"""
    order: list[str] = []
    configured = str(configured or "").strip()

    def push(host: str) -> None:
        if host and host not in order:
            order.append(host)

    if configured and configured.lower() != "auto":
        push(configured)

    has_wildcard = False
    for addr in read_udp_bind_addresses(port):
        if addr in ("0.0.0.0", "::"):
            has_wildcard = True
            push("127.0.0.1")
        elif addr.startswith("127."):
            push(addr)
        elif addr.startswith("::"):
            push("::1")
        else:
            push(addr)

    push("127.0.0.1")
    if has_wildcard or not configured or configured.lower() == "auto":
        local_ip = _detect_local_ipv4()
        if local_ip:
            push(local_ip)
    return order[:4]


def probe_host(host: str, port: int, timeout: float = 1.0) -> dict:
    """对单个地址做一次真实 A2S_INFO，返回带原始报文片段的结果（用于排查）。"""
    result = {
        "host": host,
        "port": int(port),
        "ok": False,
        "error": "",
        "elapsed_ms": 0,
        "raw_hex": "",
        "name": "",
        "map": "",
        "players": 0,
        "max_players": 0,
    }
    started = time.monotonic()
    try:
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            payload = REQUEST_HEADER + b"T" + INFO_PAYLOAD
            sock.sendto(payload, (host, int(port)))
            data, _addr = sock.recvfrom(65535)
            result["raw_hex"] = data[:48].hex()
            body = data[4:] if data.startswith(SINGLE_HEADER) else data
            info, challenge = parse_info(body)
            if challenge is not None:
                sock.sendto(REQUEST_HEADER + b"T" + INFO_PAYLOAD + challenge, (host, int(port)))
                data, _addr = sock.recvfrom(65535)
                result["raw_hex"] = data[:48].hex()
                info, challenge = parse_info(data[4:] if data.startswith(SINGLE_HEADER) else data)
                if challenge is not None:
                    raise A2SError("挑战码校验失败")
            result.update({
                "ok": True,
                "name": info.name,
                "map": info.map,
                "players": info.players,
                "max_players": info.max_players,
            })
    except socket.timeout:
        result["error"] = f"超时（{timeout:.1f} 秒内没有回包）"
    except ConnectionRefusedError:
        result["error"] = "端口拒绝（该地址/端口没有 UDP 监听）"
    except OSError as exc:
        result["error"] = f"{exc.__class__.__name__}: {exc}"
    except A2SError as exc:
        result["error"] = f"报文解析失败: {exc}"
    result["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    return result


# ---------------------------------------------------------------------------
# 对外接口（带缓存）
# ---------------------------------------------------------------------------
class ServerQuery:
    def __init__(self, host_provider, port_provider, map_index) -> None:
        self._host = host_provider
        self._port = port_provider
        self.map_index = map_index
        self._lock = threading.Lock()
        self._cache: tuple[float, bool, dict] | None = None
        self.last_used_host = ""
        self.last_candidates: list[str] = []

    def candidates(self) -> list[str]:
        host, port = self._host(), self._port()
        cands = _candidate_hosts(host, port)
        self.last_candidates = cands
        return cands

    def refresh_host(self) -> dict:
        """清缓存并重新探测一次，返回当前可用地址。"""
        with self._lock:
            self._cache = None
        return self.get(with_players=False, force=True)

    def _query(self, with_players: bool) -> dict:
        configured, port = self._host(), self._port()
        started = time.time()
        candidates = self.candidates()
        errors: list[str] = []
        info = None
        used_host = ""
        for host in candidates:
            try:
                info = query_info(host, port, timeout=0.9)
                used_host = host
                break
            except (A2SError, OSError, socket.timeout) as exc:
                errors.append(f"{host}: {exc or exc.__class__.__name__}")
        if info is None:
            return {
                "ok": False,
                "error": "；".join(errors[-3:]) or "查询失败",
                "host": configured,
                "port": port,
                "configured_host": configured,
                "tried_hosts": candidates,
                "queried_at": started,
            }

        players: list[PlayerEntry] = []
        players_error = ""
        if with_players:
            try:
                players = query_players(used_host, port)
            except (A2SError, OSError, socket.timeout) as exc:
                players_error = str(exc) or exc.__class__.__name__

        self.last_used_host = used_host
        match = self.map_index.describe(info.map)
        payload = info.as_dict()
        payload.update({
            "host": used_host,
            "port": port,
            "configured_host": configured,
            "auto_switched": bool(configured and configured.lower() != "auto" and used_host != configured),
            "tried_hosts": candidates,
            "queried_at": started,
            "players_list": [
                {"name": p.name, "score": p.score, "duration": round(p.duration, 1)} for p in players
            ],
            "players_error": players_error,
            "campaign": (match or {}).get("campaign", ""),
            "campaign_key": (match or {}).get("campaign_key", ""),
            "chapter": (match or {}).get("chapter", 0),
            "chapter_total": (match or {}).get("total", 0),
            "chapter_name": (match or {}).get("chapter_name", ""),
            "official": bool((match or {}).get("official", False)),
        })
        return payload

    def peek(self) -> dict | None:
        """只取缓存，不发网络包。用于页面首屏，避免 srcds 未启动时拖慢加载。"""
        with self._lock:
            if not self._cache:
                return None
            return dict(self._cache[2])

    def get(self, with_players: bool = True, force: bool = False) -> dict:
        now = time.time()
        configured = self._host()
        with self._lock:
            if not force and self._cache and (now - self._cache[0]) < CACHE_TTL:
                cached_has_players = self._cache[1]
                cached = dict(self._cache[2])
                if cached.get("configured_host") == configured:
                    if not cached.get("ok"):
                        return cached
                    if not with_players:
                        cached["players_list"] = []
                        return cached
                    if cached_has_players:
                        return cached
        result = self._query(with_players)
        with self._lock:
            self._cache = (now, with_players, result)
        return dict(result)
