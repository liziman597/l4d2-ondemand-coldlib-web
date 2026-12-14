# -*- coding: utf-8 -*-
"""
Steam Authentication (QR Login), Session Management, Workshop Search,
and Manual Workshop List Helpers (Zero third-party dependencies).
"""

from __future__ import annotations

import base64
import gzip
import html as html_lib
import http.cookiejar
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
SESSIONS_PATH = TOOLS_DIR / ".steam_sessions.json"
SOURCES_PATH = TOOLS_DIR / "workshop_sources.txt"

API_BEGIN_QR = "https://api.steampowered.com/IAuthenticationService/BeginAuthSessionViaQR/v1/"
API_POLL_QR = "https://api.steampowered.com/IAuthenticationService/PollAuthSessionStatus/v1/"
API_REFRESH_TOKEN = "https://api.steampowered.com/IAuthenticationService/GenerateAccessTokenForApp/v1/"
API_FINALIZE_LOGIN = "https://login.steampowered.com/jwt/finalizelogin"
API_FILE_DETAILS = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"
API_PLAYER_SUMMARIES = "https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/"
WORKSHOP_BROWSE_URL = "https://steamcommunity.com/workshop/browse/"
WORKSHOP_SUBSCRIBE_URL = "https://steamcommunity.com/sharedfiles/subscribe"
WORKSHOP_UNSUBSCRIBE_URL = "https://steamcommunity.com/sharedfiles/unsubscribe"

_CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# =========================================================================
# Minimal Pure-Python QR Code Generator (Byte mode, ECC Level L, V1..V10)
# =========================================================================

# (version, total_codewords, ec_codewords_per_block, num_blocks_g1, data_cw_g1, num_blocks_g2, data_cw_g2)
_QR_SPECS = [
    (1, 26, 7, 1, 19, 0, 0),
    (2, 44, 10, 1, 34, 0, 0),
    (3, 70, 15, 1, 55, 0, 0),
    (4, 100, 20, 1, 80, 0, 0),
    (5, 134, 26, 1, 108, 0, 0),
    (6, 172, 18, 2, 68, 0, 0),
    (7, 196, 20, 2, 78, 0, 0),
    (8, 242, 24, 2, 97, 0, 0),
    (9, 292, 30, 2, 116, 0, 0),
    (10, 346, 18, 2, 68, 2, 69),
]

_ALIGNMENT_POSITIONS = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    g = [1]
    for i in range(degree):
        ng = [0] * (len(g) + 1)
        factor = _GF_EXP[i]
        for j, coef in enumerate(g):
            ng[j] ^= coef
            ng[j + 1] ^= _gf_mul(coef, factor)
        g = ng
    return g


def _rs_remainder(data: list[int], degree: int) -> list[int]:
    gen = _rs_generator(degree)
    res = data[:] + [0] * degree
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(len(gen)):
                res[i + j] ^= _gf_mul(gen[j], coef)
    return res[len(data):]


def make_qr_matrix(text: str) -> list[list[bool]]:
    """Generate a standard QR code boolean matrix (True=dark) for the given text."""
    raw = text.encode("utf-8")
    spec = None
    for s in _QR_SPECS:
        ver, _tot, _ec, nb1, dc1, nb2, dc2 = s
        cap_cw = nb1 * dc1 + nb2 * dc2
        header_bits = 4 + (8 if ver <= 9 else 16)
        if header_bits + len(raw) * 8 <= cap_cw * 8:
            spec = s
            break
    if spec is None:
        raise ValueError("QR text too long")

    ver, _tot, ec_len, nb1, dc1, nb2, dc2 = spec
    cap_cw = nb1 * dc1 + nb2 * dc2

    bits: list[int] = []

    def push_bits(val: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((val >> shift) & 1)

    push_bits(0b0100, 4)  # Byte mode
    push_bits(len(raw), 8 if ver <= 9 else 16)
    for b in raw:
        push_bits(b, 8)
    term = min(4, cap_cw * 8 - len(bits))
    push_bits(0, term)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_cw = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for b in bits[i:i + 8]:
            byte_val = (byte_val << 1) | b
        data_cw.append(byte_val)

    pad_bytes = [0xEC, 0x11]
    idx = 0
    while len(data_cw) < cap_cw:
        data_cw.append(pad_bytes[idx % 2])
        idx += 1

    blocks_data: list[list[int]] = []
    blocks_ec: list[list[int]] = []
    pos = 0
    for count, length in ((nb1, dc1), (nb2, dc2)):
        for _ in range(count):
            blk = data_cw[pos:pos + length]
            pos += length
            blocks_data.append(blk)
            blocks_ec.append(_rs_remainder(blk, ec_len))

    final_cw: list[int] = []
    max_d = max(len(b) for b in blocks_data)
    for i in range(max_d):
        for blk in blocks_data:
            if i < len(blk):
                final_cw.append(blk[i])
    for i in range(ec_len):
        for ec in blocks_ec:
            final_cw.append(ec[i])

    final_bits: list[int] = []
    for cw in final_cw:
        for shift in range(7, -1, -1):
            final_bits.append((cw >> shift) & 1)

    size = ver * 4 + 17
    mat = [[False] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: bool) -> None:
        mat[r][c] = val
        is_func[r][c] = True

    def draw_finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < size and 0 <= c < size:
                    dark = (0 <= dr <= 6 and 0 <= dc <= 6) and (
                        dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                    set_func(r, c, dark)

    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        dark = (i % 2 == 0)
        set_func(6, i, dark)
        set_func(i, 6, dark)

    # Alignment patterns
    apos = _ALIGNMENT_POSITIONS.get(ver, [])
    for ar in apos:
        for ac in apos:
            if is_func[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = (abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0))
                    set_func(ar + dr, ac + dc, dark)

    # Reserve format info areas + dark module
    for i in range(9):
        if not is_func[8][i]:
            set_func(8, i, False)
        if not is_func[i][8]:
            set_func(i, 8, False)
    for i in range(size - 8, size):
        set_func(8, i, False)
    for i in range(size - 7, size):
        set_func(i, 8, False)
    set_func(size - 8, 8, True)

    if ver >= 7:
        # Reserve version info blocks
        for i in range(6):
            for j in range(3):
                set_func(i, size - 11 + j, False)
                set_func(size - 11 + j, i, False)

    # Place data bits
    bit_idx = 0
    up = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    b = final_bits[bit_idx] if bit_idx < len(final_bits) else 0
                    bit_idx += 1
                    mat[row][c] = bool(b)
        up = not up
        col -= 2

    # Apply mask 0: (r + c) % 2 == 0
    for r in range(size):
        for c in range(size):
            if not is_func[r][c] and ((r + c) % 2 == 0):
                mat[r][c] = not mat[r][c]

    # Format info for ECC L (01) + Mask 0 (000) -> data = 01000, BCH + mask 0x5412 -> 111011111000100
    fmt_bits = [1, 1, 1, 0, 1, 1, 1, 1, 1, 0, 0, 0, 1, 0, 0]
    coords1 = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8), (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)]
    coords2 = [(size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8), (size - 5, 8), (size - 6, 8), (size - 7, 8), (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5), (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1)]
    for i, b in enumerate(fmt_bits):
        r1, c1 = coords1[i]
        r2, c2 = coords2[i]
        mat[r1][c1] = bool(b)
        mat[r2][c2] = bool(b)

    # Version info for V7..V10
    if ver >= 7:
        v_rem = ver << 12
        gen_v = 0x1F25
        for shift in range(5, -1, -1):
            if (v_rem >> (shift + 12)) & 1:
                v_rem ^= (gen_v << shift)
        v_bits = (ver << 12) | v_rem
        for i in range(18):
            bit = bool((v_bits >> i) & 1)
            a, b = i // 3, size - 11 + (i % 3)
            mat[a][b] = bit
            mat[b][a] = bit

    return mat


# =========================================================================
# Steam QR Authentication & Session Storage
# =========================================================================

def _post_form_json(url: str, data: dict, timeout: int = 20) -> dict:
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _get_json(url: str, timeout: int = 20) -> dict:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _decode_jwt_payload(token: str) -> dict:
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return {}
        b64 = parts[1] + "=" * (-len(parts[1]) % 4)
        return json.loads(base64.urlsafe_b64decode(b64).decode("utf-8", errors="replace"))
    except Exception:
        return {}


def begin_qr_auth(device_name: str = "L4D2 On-Demand Map Manager") -> dict:
    """Start a Steam App QR auth session. Returns client_id, request_id, challenge_url, interval."""
    res = _post_form_json(API_BEGIN_QR, {
        "device_friendly_name": device_name,
        "platform_type": "2",  # k_EAuthTokenPlatformType_WebBrowser
        "website_id": "Community",
    })
    resp = res.get("response", {})
    if not resp.get("challenge_url"):
        raise RuntimeError(f"Steam QR init failed: {res}")
    return {
        "client_id": str(resp.get("client_id", "")),
        "request_id": str(resp.get("request_id", "")),
        "challenge_url": str(resp.get("challenge_url", "")),
        "interval": float(resp.get("interval", 5.0) or 5.0),
    }


def poll_qr_auth(client_id: str, request_id: str) -> dict:
    """Poll Steam QR auth status. Returns status ('pending'|'ok'|'expired') and account info if ok."""
    res = _post_form_json(API_POLL_QR, {
        "client_id": client_id,
        "request_id": request_id,
    })
    resp = res.get("response", {})
    if resp.get("refresh_token"):
        refresh_token = str(resp["refresh_token"])
        access_token = str(resp.get("access_token", ""))
        account_name = str(resp.get("account_name", ""))
        payload = _decode_jwt_payload(refresh_token) or _decode_jwt_payload(access_token)
        steamid64 = str(payload.get("sub", ""))
        account_id = ""
        if steamid64.isdigit() and int(steamid64) > 76561197960265728:
            account_id = str(int(steamid64) - 76561197960265728)
        persona_name = account_name
        if steamid64:
            try:
                p_res = _get_json(
                    f"{API_PLAYER_SUMMARIES}?steamids={steamid64}"
                )
                players = p_res.get("response", {}).get("players", [])
                if players and players[0].get("personaname"):
                    persona_name = str(players[0]["personaname"])
            except Exception:
                pass
        acc_obj = {
            "account_id": account_id,
            "steamid64": steamid64,
            "account_name": account_name,
            "persona_name": persona_name or account_name or steamid64,
            "refresh_token": refresh_token,
            "access_token": access_token,
            "source": "qr",
        }
        try:
            c_sid, c_sls = _exchange_community_cookie(acc_obj)
            if c_sid and c_sls:
                acc_obj["community_sessionid"] = c_sid
                acc_obj["community_login_secure"] = c_sls
        except Exception:
            pass
        return {
            "status": "ok",
            "account": acc_obj,
        }
    if resp.get("new_challenge_url"):
        return {
            "status": "refresh_qr",
            "challenge_url": str(resp["new_challenge_url"]),
            "client_id": str(resp.get("new_client_id", client_id)),
        }
    return {"status": "pending"}


def load_saved_sessions() -> list[dict]:
    if not SESSIONS_PATH.is_file():
        return []
    try:
        data = json.loads(SESSIONS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_session_account(account: dict) -> None:
    sessions = load_saved_sessions()
    key = account.get("steamid64") or account.get("account_id")
    sessions = [s for s in sessions if (s.get("steamid64") or s.get("account_id")) != key]
    sessions.insert(0, account)
    SESSIONS_PATH.write_text(json.dumps(sessions, ensure_ascii=False, indent=2), encoding="utf-8")


def remove_session_account(account_id: str) -> None:
    sessions = load_saved_sessions()
    sessions = [s for s in sessions if s.get("account_id") != account_id and s.get("steamid64") != account_id]
    SESSIONS_PATH.write_text(json.dumps(sessions, ensure_ascii=False, indent=2), encoding="utf-8")


def get_saved_session(account_id: str = "") -> dict | None:
    sessions = load_saved_sessions()
    if not sessions:
        return None
    if account_id:
        for s in sessions:
            if str(s.get("account_id")) == str(account_id) or str(s.get("steamid64")) == str(account_id):
                return s
    return None


def _is_jwt_valid(token: str, margin_sec: int = 90) -> bool:
    if not token:
        return False
    payload = _decode_jwt_payload(token)
    exp = int(payload.get("exp") or 0)
    return exp > int(time.time()) + margin_sec


def _refresh_access_token(steamid64: str, refresh_token: str) -> str:
    res = _post_form_json(API_REFRESH_TOKEN, {
        "refresh_token": refresh_token,
        "steamid": steamid64,
        "renewal_type": "1",
    })
    return str((res.get("response") or {}).get("access_token") or "")


def _exchange_community_cookie(session: dict) -> tuple[str, str]:
    """Exchange QR refresh_token for official steamcommunity.com steamLoginSecure + sessionid."""
    refresh_token = str(session.get("refresh_token") or "")
    steamid64 = str(session.get("steamid64") or "")
    access_token = str(session.get("access_token") or "")
    sid = str(session.get("community_sessionid") or "") or secrets.token_hex(12)

    # 1. Official Steam Web finalize login -> settoken cookie jar flow
    if refresh_token:
        try:
            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            fin_body = urllib.parse.urlencode({
                "nonce": refresh_token,
                "sessionid": sid,
                "redir": "https://steamcommunity.com/",
            }).encode("utf-8")
            fin_req = urllib.request.Request(
                API_FINALIZE_LOGIN,
                data=fin_body,
                headers={
                    "User-Agent": _CHROME_UA,
                    "Origin": "https://steamcommunity.com",
                    "Referer": "https://steamcommunity.com/",
                    "Cookie": f"sessionid={sid}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                method="POST",
            )
            with opener.open(fin_req, timeout=20) as resp:
                fin_data = json.loads(resp.read().decode("utf-8", errors="replace"))
            for info in fin_data.get("transfer_info") or []:
                t_url = str(info.get("url") or "")
                if "steamcommunity.com" not in t_url:
                    continue
                t_params = dict(info.get("params") or {})
                t_params["steamID"] = str(fin_data.get("steamID") or steamid64)
                set_req = urllib.request.Request(
                    t_url,
                    data=urllib.parse.urlencode(t_params).encode("utf-8"),
                    headers={
                        "User-Agent": _CHROME_UA,
                        "Origin": "https://steamcommunity.com",
                        "Referer": "https://steamcommunity.com/",
                        "Cookie": f"sessionid={sid}",
                        "Content-Type": "application/x-www-form-urlencoded",
                    },
                    method="POST",
                )
                with opener.open(set_req, timeout=20) as set_resp:
                    set_resp.read()
                    for sc_hdr in set_resp.headers.get_all("Set-Cookie") or []:
                        m_sls = re.search(r"steamLoginSecure=([^;]+)", sc_hdr)
                        if m_sls and m_sls.group(1).strip().strip('"'):
                            return sid, m_sls.group(1).strip().strip('"')
                for c in jar:
                    if c.name == "steamLoginSecure" and c.value:
                        return sid, str(c.value).strip().strip('"')
        except Exception:
            pass

    # 2. Fallback: refresh JWT access_token and build standard steamLoginSecure cookie
    if not _is_jwt_valid(access_token) and refresh_token and steamid64:
        try:
            new_at = _refresh_access_token(steamid64, refresh_token)
            if new_at:
                access_token = new_at
                session["access_token"] = new_at
        except Exception:
            pass

    if steamid64 and access_token:
        return sid, f"{steamid64}%7C%7C{access_token}"
    return "", ""


def _read_resp_bytes(resp_or_err) -> bytes:
    raw = resp_or_err.read()
    enc = ""
    try:
        enc = str(resp_or_err.headers.get("Content-Encoding") or "").lower()
    except Exception:
        pass
    if enc == "gzip" or raw[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(raw)
        except Exception:
            pass
    return raw


def subscribe_workshop_items(account_id: str, wids: list[str], unsubscribe: bool = False) -> dict:
    """
    Subscribe or unsubscribe one or more L4D2 (AppID 550) Steam Workshop items
    using the user's QR-authenticated Steam session.
    """
    clean_ids = [str(w).strip() for w in (wids or []) if str(w).strip().isdigit()]
    if not clean_ids:
        return {"ok": False, "error": "No valid Workshop IDs"}

    session = get_saved_session(account_id)
    if session is None:
        # Fallback: if any QR session exists and caller didn't specify a conflicting local-only account
        all_sessions = load_saved_sessions()
        if not account_id and all_sessions:
            session = all_sessions[0]
        else:
            return {"ok": False, "need_qr_login": True, "wids": clean_ids, "unsubscribe": unsubscribe}

    sid = str(session.get("community_sessionid") or "")
    sls = str(session.get("community_login_secure") or "")
    if not sid or not sls:
        sid, sls = _exchange_community_cookie(session)
        if sid and sls:
            session["community_sessionid"] = sid
            session["community_login_secure"] = sls
            save_session_account(session)

    if not sid or not sls:
        return {"ok": False, "need_qr_login": True, "wids": clean_ids, "unsubscribe": unsubscribe}

    endpoint = WORKSHOP_UNSUBSCRIBE_URL if unsubscribe else WORKSHOP_SUBSCRIBE_URL
    succeeded: list[str] = []
    failed: list[dict] = []

    def do_one(wid: str, cur_sid: str, cur_sls: str) -> tuple[bool, bool, str]:
        body = urllib.parse.urlencode({
            "id": wid,
            "appid": "550",
            "sessionid": cur_sid,
        }).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "User-Agent": _CHROME_UA,
                "Origin": "https://steamcommunity.com",
                "Referer": f"https://steamcommunity.com/sharedfiles/filedetails/?id={wid}",
                "X-Requested-With": "XMLHttpRequest",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Cookie": f"sessionid={cur_sid}; steamLoginSecure={cur_sls}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(_read_resp_bytes(resp).decode("utf-8", errors="replace"))
            sc = int(data.get("success", 0) or 0)
            if sc == 1:
                return True, False, ""
            return False, (sc in (2, 15, 21)), f"Steam returned success={sc}"
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                return False, True, f"HTTP {exc.code}"
            return False, False, f"HTTP {exc.code}"
        except Exception as exc:
            return False, False, str(exc)

    refreshed = False
    for wid in clean_ids:
        ok, auth_err, err_msg = do_one(wid, sid, sls)
        if not ok and auth_err and not refreshed:
            refreshed = True
            new_sid, new_sls = _exchange_community_cookie(session)
            if new_sid and new_sls:
                sid, sls = new_sid, new_sls
                session["community_sessionid"] = sid
                session["community_login_secure"] = sls
                save_session_account(session)
                ok, auth_err, err_msg = do_one(wid, sid, sls)
        if ok:
            succeeded.append(wid)
        else:
            if auth_err:
                return {"ok": False, "need_qr_login": True, "wids": clean_ids, "unsubscribe": unsubscribe, "error": err_msg}
            failed.append({"wid": wid, "error": err_msg})

    return {
        "ok": len(succeeded) > 0,
        "unsubscribe": unsubscribe,
        "succeeded": succeeded,
        "failed": failed,
    }


# =========================================================================
# Steam Workshop Browser (SSR JSON), Detail Gallery & Manual List Helpers
# =========================================================================

L4D2_TAG_GROUPS = [
    {
        "key": "game_content",
        "en": "GAME CONTENT",
        "zh": "游戏内容",
        "tags": [
            {"id": "Campaigns", "en": "Campaigns", "zh": "战役 / 地图"},
            {"id": "Weapons", "en": "Weapons", "zh": "武器"},
            {"id": "Items", "en": "Items", "zh": "物品"},
            {"id": "Sounds", "en": "Sounds", "zh": "音效"},
            {"id": "Scripts", "en": "Scripts", "zh": "脚本"},
            {"id": "UI", "en": "UI", "zh": "界面 / HUD"},
            {"id": "Textures", "en": "Textures", "zh": "材质"},
            {"id": "Models", "en": "Models", "zh": "模型"},
            {"id": "Miscellaneous", "en": "Miscellaneous", "zh": "杂项"},
        ],
    },
    {
        "key": "game_modes",
        "en": "GAME MODES",
        "zh": "游戏模式",
        "tags": [
            {"id": "Single Player", "en": "Single Player", "zh": "单人游戏"},
            {"id": "Co-op", "en": "Co-op", "zh": "合作战役"},
            {"id": "Versus", "en": "Versus", "zh": "对抗模式"},
            {"id": "Scavenge", "en": "Scavenge", "zh": "清道夫"},
            {"id": "Survival", "en": "Survival", "zh": "生存模式"},
            {"id": "Realism", "en": "Realism", "zh": "写实模式"},
            {"id": "Mutations", "en": "Mutations", "zh": "突变模式"},
        ],
    },
    {
        "key": "survivors",
        "en": "SURVIVORS",
        "zh": "生还者",
        "tags": [
            {"id": "Survivors", "en": "Survivors", "zh": "全部生还者"},
            {"id": "Bill", "en": "Bill", "zh": "比尔 (Bill)"},
            {"id": "Francis", "en": "Francis", "zh": "弗朗西斯 (Francis)"},
            {"id": "Louis", "en": "Louis", "zh": "路易斯 (Louis)"},
            {"id": "Zoey", "en": "Zoey", "zh": "佐伊 (Zoey)"},
            {"id": "Coach", "en": "Coach", "zh": "教练 (Coach)"},
            {"id": "Ellis", "en": "Ellis", "zh": "艾利斯 (Ellis)"},
            {"id": "Nick", "en": "Nick", "zh": "尼克 (Nick)"},
            {"id": "Rochelle", "en": "Rochelle", "zh": "罗雪儿 (Rochelle)"},
        ],
    },
    {
        "key": "infected",
        "en": "INFECTED",
        "zh": "感染者",
        "tags": [
            {"id": "Common Infected", "en": "Common Infected", "zh": "普通感染者"},
            {"id": "Special Infected", "en": "Special Infected", "zh": "特殊感染者"},
            {"id": "Boomer", "en": "Boomer", "zh": "Boomer (胖子)"},
            {"id": "Charger", "en": "Charger", "zh": "Charger (牛)"},
            {"id": "Hunter", "en": "Hunter", "zh": "Hunter (猎手)"},
            {"id": "Jockey", "en": "Jockey", "zh": "Jockey (猴子)"},
            {"id": "Smoker", "en": "Smoker", "zh": "Smoker (舌头)"},
            {"id": "Spitter", "en": "Spitter", "zh": "Spitter (口水)"},
            {"id": "Tank", "en": "Tank", "zh": "Tank (坦克)"},
            {"id": "Witch", "en": "Witch", "zh": "Witch (女巫)"},
        ],
    },
    {
        "key": "weapons",
        "en": "WEAPONS",
        "zh": "武器分类",
        "tags": [
            {"id": "Grenade Launcher", "en": "Grenade Launcher", "zh": "榴弹发射器"},
            {"id": "M60", "en": "M60", "zh": "M60 机枪"},
            {"id": "Melee", "en": "Melee", "zh": "近战武器"},
            {"id": "Pistol", "en": "Pistol", "zh": "手枪"},
            {"id": "Rifle", "en": "Rifle", "zh": "步枪"},
            {"id": "Shotgun", "en": "Shotgun", "zh": "霰弹枪"},
            {"id": "SMG", "en": "SMG", "zh": "冲锋枪"},
            {"id": "Sniper", "en": "Sniper", "zh": "狙击枪"},
            {"id": "Throwable", "en": "Throwable", "zh": "投掷物"},
        ],
    },
    {
        "key": "items",
        "en": "ITEMS",
        "zh": "医疗与道具",
        "tags": [
            {"id": "Adrenaline", "en": "Adrenaline", "zh": "肾上腺素"},
            {"id": "Defibrillator", "en": "Defibrillator", "zh": "电击器"},
            {"id": "Medkit", "en": "Medkit", "zh": "医疗包"},
            {"id": "Pills", "en": "Pills", "zh": "止痛药"},
            {"id": "Other", "en": "Other", "zh": "其他道具"},
        ],
    },
]

_BROWSE_CACHE: dict[tuple, tuple[float, dict]] = {}
_DETAIL_CACHE: dict[str, tuple[float, dict]] = {}
_ITEM_SUMMARY_CACHE: dict[str, dict] = {}
_CACHE_TTL_BROWSE = 300.0
_CACHE_TTL_DETAIL = 600.0


def _fetch_html(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _CHROME_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _avatar_from_sha(sha_obj) -> str:
    if isinstance(sha_obj, dict) and isinstance(sha_obj.get("v"), list) and len(sha_obj["v"]) == 20:
        try:
            hex_str = bytes(sha_obj["v"]).hex()
            if hex_str != "0" * 40:
                return f"https://avatars.fastly.steamstatic.com/{hex_str}_medium.jpg"
        except Exception:
            pass
    return ""


def _parse_ssr_browse(html_text: str) -> dict | None:
    """Parse Steam's modern React SSR embedded JSON for /workshop/browse."""
    for script_body in re.findall(r"<script[^>]*>(.*?)</script>", html_text, re.S):
        s = script_body.strip()
        if not s.startswith("{") or '"renderContext"' not in s:
            continue
        try:
            root = json.loads(s)
            rc = root.get("renderContext") or {}
            qd_raw = rc.get("queryData")
            qd = json.loads(qd_raw) if isinstance(qd_raw, str) else qd_raw
            if not isinstance(qd, dict):
                continue
            queries = qd.get("queries") or []
            browse_data = None
            players: dict[str, dict] = {}
            for q in queries:
                qk = q.get("queryKey") or []
                if not isinstance(qk, list) or not qk:
                    continue
                st_data = (q.get("state") or {}).get("data")
                if qk[0] == "workshop_browse" and isinstance(st_data, dict):
                    browse_data = st_data
                elif qk[0] == "PlayerLinkDetails" and len(qk) >= 2 and isinstance(st_data, dict):
                    pub = st_data.get("public_data") or {}
                    players[str(qk[1])] = {
                        "name": str(pub.get("persona_name") or ""),
                        "avatar": _avatar_from_sha(pub.get("sha_digest_avatar")),
                        "profile_url": str(pub.get("profile_url") or ""),
                    }
            if browse_data is None:
                continue

            items: list[dict] = []
            for r in browse_data.get("results") or []:
                wid = str(r.get("publishedfileid") or "").strip()
                if not wid:
                    continue
                creator_id = str(r.get("creator") or "")
                p_info = players.get(creator_id, {})
                tags = []
                for t in r.get("tags") or []:
                    tname = str(t.get("tag") or t.get("display_name") or "").strip()
                    if tname and tname not in tags:
                        tags.append(tname)
                item = {
                    "wid": wid,
                    "title": str(r.get("title") or wid).replace("\r", " ").replace("\n", " ").strip(),
                    "short_description": str(r.get("short_description") or "").strip(),
                    "preview_url": str(r.get("preview_url") or "").strip(),
                    "creator": creator_id,
                    "author": p_info.get("name") or creator_id,
                    "author_avatar": p_info.get("avatar") or "",
                    "size": int(r.get("file_size") or 0),
                    "time_created": int(r.get("time_created") or 0),
                    "time_updated": int(r.get("time_updated") or 0),
                    "star_rating": int(r.get("star_rating") or 0),
                    "total_votes": int(r.get("total_votes") or 0),
                    "subscriptions": int(r.get("subscriptions") or 0),
                    "favorited": int(r.get("favorited") or 0),
                    "views": int(r.get("views") or 0),
                    "num_comments": int(r.get("num_comments_public") or 0),
                    "tags": tags,
                }
                _ITEM_SUMMARY_CACHE[wid] = item
                items.append(item)

            return {
                "items": items,
                "current_page": int(browse_data.get("current_page") or 1),
                "total_pages": int(browse_data.get("total_pages") or 1),
                "total_count": int(browse_data.get("total_count") or len(items)),
            }
        except Exception:
            continue
    return None


def browse_workshop(
    query: str = "",
    sort: str = "trend",
    days: int = 7,
    tags: list[str] | None = None,
    page: int = 1,
    id_mode: bool = False,
) -> dict:
    """
    Full-featured L4D2 (AppID 550) Workshop browser supporting sorting, timeframe,
    official multi-tag filters, keyword/ID search, and pagination.
    """
    q = (query or "").strip()
    clean_tags = sorted({str(t).strip() for t in (tags or []) if str(t).strip()})
    page = max(1, int(page or 1))
    valid_sorts = {"trend", "toprated", "totaluniquesubscribers", "lastupdated", "mostrecent", "textsearch"}
    eff_sort = sort if sort in valid_sorts else "trend"
    if q and not id_mode and eff_sort == "trend":
        eff_sort = "textsearch"

    # Direct ID or URL lookup (or explicit ID search mode)
    direct_ids: list[str] = []
    if q:
        url_ids = re.findall(r"[?&]id=(\d+)", q)
        if url_ids:
            direct_ids = list(dict.fromkeys(url_ids))
        elif q.isdigit():
            direct_ids = [q]
        elif id_mode:
            direct_ids = list(dict.fromkeys(re.findall(r"\b(\d{6,})\b", q)))

    if direct_ids:
        payload: dict[str, str] = {"itemcount": str(len(direct_ids))}
        for i, wid in enumerate(direct_ids):
            payload[f"publishedfileids[{i}]"] = wid
        res = _post_form_json(API_FILE_DETAILS, payload)
        details = res.get("response", {}).get("publishedfiledetails", [])
        items: list[dict] = []
        for d in details:
            if int(d.get("result", 0) or 0) != 1:
                continue
            wid = str(d.get("publishedfileid", ""))
            cached = _ITEM_SUMMARY_CACHE.get(wid, {})
            item = {
                "wid": wid,
                "title": str(d.get("title", wid)).replace("\r", " ").replace("\n", " ").strip(),
                "short_description": str(d.get("description", ""))[:220],
                "preview_url": str(d.get("preview_url", "")),
                "creator": str(d.get("creator", "")),
                "author": cached.get("author") or str(d.get("creator", "")),
                "author_avatar": cached.get("author_avatar") or "",
                "size": int(d.get("file_size", 0) or 0),
                "time_created": int(d.get("time_created", 0) or 0),
                "time_updated": int(d.get("time_updated", 0) or 0),
                "star_rating": int(cached.get("star_rating", 0)),
                "total_votes": int(cached.get("total_votes", 0)),
                "subscriptions": int(d.get("subscriptions", 0) or 0),
                "favorited": int(d.get("favorited", 0) or 0),
                "views": int(d.get("views", 0) or 0),
                "num_comments": int(cached.get("num_comments", 0)),
                "tags": [str(t.get("tag", "")) for t in (d.get("tags") or []) if t.get("tag")],
            }
            _ITEM_SUMMARY_CACHE[wid] = item
            items.append(item)
        return {
            "items": items,
            "current_page": 1,
            "total_pages": 1,
            "total_count": len(items),
            "browse_url": f"https://steamcommunity.com/sharedfiles/filedetails/?id={direct_ids[0]}",
        }

    # Build Steam Workshop Browse URL
    qparams: list[tuple[str, str]] = [
        ("appid", "550"),
        ("browsesort", eff_sort),
        ("section", "readytouseitems"),
        ("p", str(page)),
    ]
    if eff_sort in ("trend", "toprated"):
        qparams.append(("days", str(days)))
    if q:
        qparams.append(("searchtext", q))
    for t in clean_tags:
        qparams.append(("requiredtags[]", t))

    browse_url = f"{WORKSHOP_BROWSE_URL}?{urllib.parse.urlencode(qparams)}"
    cache_key = (q, eff_sort, days if eff_sort in ("trend", "toprated") else None, tuple(clean_tags), page)
    now = time.monotonic()
    cached_entry = _BROWSE_CACHE.get(cache_key)
    if cached_entry and (now - cached_entry[0]) < _CACHE_TTL_BROWSE:
        return cached_entry[1]

    html_text = _fetch_html(browse_url, timeout=22)
    parsed = _parse_ssr_browse(html_text)
    if parsed is not None:
        parsed["browse_url"] = browse_url
        _BROWSE_CACHE[cache_key] = (now, parsed)
        return parsed

    # Fallback: legacy regex + GetPublishedFileDetails
    seen: set[str] = set()
    wids: list[str] = []
    matches = re.findall(r'filedetails/\?id=(\d+)(?:&amp;|&)searchtext=', html_text)
    if not matches:
        matches = re.findall(r'filedetails/\?id=(\d+)', html_text)
    for wid in matches:
        if wid not in seen:
            seen.add(wid)
            wids.append(wid)
        if len(wids) >= 30:
            break

    items = []
    if wids:
        payload = {"itemcount": str(len(wids))}
        for i, wid in enumerate(wids):
            payload[f"publishedfileids[{i}]"] = wid
        res = _post_form_json(API_FILE_DETAILS, payload)
        by_id = {
            str(d.get("publishedfileid", "")): d
            for d in res.get("response", {}).get("publishedfiledetails", [])
            if int(d.get("result", 0) or 0) == 1
        }
        for wid in wids:
            d = by_id.get(wid)
            if not d:
                continue
            item = {
                "wid": wid,
                "title": str(d.get("title", wid)).replace("\r", " ").replace("\n", " ").strip(),
                "short_description": str(d.get("description", ""))[:220],
                "preview_url": str(d.get("preview_url", "")),
                "creator": str(d.get("creator", "")),
                "author": str(d.get("creator", "")),
                "author_avatar": "",
                "size": int(d.get("file_size", 0) or 0),
                "time_created": int(d.get("time_created", 0) or 0),
                "time_updated": int(d.get("time_updated", 0) or 0),
                "star_rating": 0,
                "total_votes": 0,
                "subscriptions": int(d.get("subscriptions", 0) or 0),
                "favorited": int(d.get("favorited", 0) or 0),
                "views": int(d.get("views", 0) or 0),
                "num_comments": 0,
                "tags": [str(t.get("tag", "")) for t in (d.get("tags") or []) if t.get("tag")],
            }
            _ITEM_SUMMARY_CACHE[wid] = item
            items.append(item)

    result = {
        "items": items,
        "current_page": page,
        "total_pages": page + (1 if len(items) >= 24 else 0),
        "total_count": len(items),
        "browse_url": browse_url,
    }
    _BROWSE_CACHE[cache_key] = (now, result)
    return result


def get_workshop_detail(wid: str) -> dict:
    """
    Fetch full Workshop item details including multi-image gallery, YouTube video previews,
    star rating, creator avatar, required items, stats, and full BBCode description.
    """
    clean_id = str(wid or "").strip()
    if not clean_id.isdigit():
        raise ValueError("Invalid Workshop ID")

    now = time.monotonic()
    cached = _DETAIL_CACHE.get(clean_id)
    if cached and (now - cached[0]) < _CACHE_TTL_DETAIL:
        return cached[1]

    # Step 1: Reliable Steam Web API metadata (never rate-limited like HTML)
    res = _post_form_json(API_FILE_DETAILS, {
        "itemcount": "1",
        "publishedfileids[0]": clean_id,
    })
    details = res.get("response", {}).get("publishedfiledetails", [])
    api_d = details[0] if details and int(details[0].get("result", 0) or 0) == 1 else {}
    summary = _ITEM_SUMMARY_CACHE.get(clean_id, {})

    preview_url = str(api_d.get("preview_url") or summary.get("preview_url") or "").strip()
    media: list[dict] = []
    seen_media: set[str] = set()

    def add_image(url: str, thumb: str = "") -> None:
        u = (url or "").strip()
        if not u:
            return
        norm = u.split("?")[0]
        if norm in seen_media:
            return
        seen_media.add(norm)
        media.append({"type": "image", "url": u, "thumb": thumb or u})

    def add_video(yt_id: str) -> None:
        yid = (yt_id or "").strip()
        if not yid or f"yt:{yid}" in seen_media:
            return
        seen_media.add(f"yt:{yid}")
        media.append({
            "type": "video",
            "youtube_id": yid,
            "thumb": f"https://i.ytimg.com/vi/{yid}/hqdefault.jpg",
            "embed_url": f"https://www.youtube.com/embed/{yid}?autoplay=1&rel=0",
            "watch_url": f"https://www.youtube.com/watch?v={yid}",
        })

    star_rating = int(summary.get("star_rating") or 0)
    total_votes = int(summary.get("total_votes") or 0)
    ratings_text = ""
    author = str(summary.get("author") or api_d.get("creator") or "")
    author_avatar = str(summary.get("author_avatar") or "")
    required_items: list[dict] = []

    # Step 2: Enrich gallery (all screenshots, YouTube videos, required items, creator avatar) from filedetails HTML
    detail_url = f"https://steamcommunity.com/sharedfiles/filedetails/?id={clean_id}"
    try:
        dhtml = _fetch_html(detail_url, timeout=18)

        # Videos (YouTube IDs from rgMovieFlashvars / highlight strip / thumbnails)
        yt_matches = re.findall(
            r'YOUTUBE_VIDEO_ID["\']?\s*[:=]\s*["\']([A-Za-z0-9_-]{6,})["\']'
            r'|youtube\.com/embed/([A-Za-z0-9_-]{6,})'
            r'|img\.youtube\.com/vi/([A-Za-z0-9_-]{6,})'
            r'|i\.ytimg\.com/vi/([A-Za-z0-9_-]{6,})',
            dhtml,
        )
        for tup in yt_matches:
            yid = next((x for x in tup if x), "")
            if yid:
                add_video(yid)

        # Full-res screenshots from highlight strip thumbnails, JS arrays & ShowEnlargedImagePreview
        for raw_thumb in re.findall(r'highlight_strip_screenshot[^>]*>\s*<img[^>]+src="([^"]+)"', dhtml, re.S):
            base_url = raw_thumb.split("?")[0]
            thumb_hq = f"{base_url}?imw=268&imh=150&ima=fit&impolicy=Letterbox&imcolor=%23000000&letterbox=true"
            add_image(base_url, thumb=thumb_hq)
        for url in re.findall(r'rgFullScreenshotURLs\s*\[\s*[\'"]?\d+[\'"]?\s*\]\s*=\s*[\'"]([^\'"]+)[\'"]', dhtml):
            add_image(url.replace(r"\/", "/"))
        for url in re.findall(r"ShowEnlargedImagePreview\(\s*'([^']+)'", dhtml):
            add_image(url)
        for url in re.findall(r'rgScreenshotURLs\s*\[\s*[\'"]?\d+[\'"]?\s*\]\s*=\s*[\'"]([^\'"]+)[\'"]', dhtml):
            add_image(url.replace(r"\/", "/"))

        # Star rating & rating count
        star_m = re.search(r'class="fileRatingDetails"[^>]*>.*?/(\d)-star(?:_large)?\.png', dhtml, re.S)
        if star_m:
            star_rating = int(star_m.group(1))
        num_m = re.search(r'class="numRatings"[^>]*>(.*?)</div>', dhtml, re.S)
        if num_m:
            ratings_text = html_lib.unescape(re.sub(r"<[^>]+>", "", num_m.group(1))).strip()
            digits = re.sub(r"[^\d]", "", ratings_text)
            if digits.isdigit():
                total_votes = int(digits)

        # Creator display name & avatar
        creator_m = re.search(r'class="creatorsBlock".*?class="friendBlockContent"[^>]*>(.*?)<br', dhtml, re.S)
        if creator_m:
            cname = html_lib.unescape(re.sub(r"<[^>]+>", "", creator_m.group(1))).strip()
            if cname:
                author = cname
        avatar_m = re.search(r'class="creatorsBlock".*?class="playerAvatar[^"]*"[^>]*>.*?<img[^>]+src="([^"]+)"', dhtml, re.S)
        if avatar_m:
            author_avatar = avatar_m.group(1).strip()

        # Required items (dependencies / multi-part packs)
        req_m = re.search(r'id="RequiredItems"[^>]*>(.*?)</div>\s*</div>', dhtml, re.S)
        if req_m:
            seen_req: set[str] = set()
            for r_wid, r_title in re.findall(
                r'filedetails/\?id=(\d+)[^>]*>.*?class="requiredItem"[^>]*>(.*?)</div>',
                req_m.group(1),
                re.S,
            ):
                if r_wid not in seen_req and r_wid != clean_id:
                    seen_req.add(r_wid)
                    required_items.append({
                        "wid": r_wid,
                        "title": html_lib.unescape(re.sub(r"<[^>]+>", "", r_title)).strip() or r_wid,
                    })
    except Exception:
        pass

    # Always guarantee main preview image exists in gallery
    if preview_url:
        add_image(preview_url)

    tags = [str(t.get("tag", "")) for t in (api_d.get("tags") or []) if t.get("tag")]
    if not tags:
        tags = list(summary.get("tags") or [])

    detail = {
        "wid": clean_id,
        "title": str(api_d.get("title") or summary.get("title") or clean_id).replace("\r", " ").replace("\n", " ").strip(),
        "description": str(api_d.get("description") or summary.get("short_description") or ""),
        "preview_url": preview_url,
        "media": media,
        "creator": str(api_d.get("creator") or summary.get("creator") or ""),
        "author": author or str(api_d.get("creator") or ""),
        "author_avatar": author_avatar,
        "size": int(api_d.get("file_size") or summary.get("size") or 0),
        "time_created": int(api_d.get("time_created") or summary.get("time_created") or 0),
        "time_updated": int(api_d.get("time_updated") or summary.get("time_updated") or 0),
        "star_rating": star_rating,
        "total_votes": total_votes,
        "ratings_text": ratings_text,
        "views": int(api_d.get("views") or summary.get("views") or 0),
        "subscriptions": int(api_d.get("subscriptions") or summary.get("subscriptions") or 0),
        "favorited": int(api_d.get("favorited") or summary.get("favorited") or 0),
        "lifetime_subscriptions": int(api_d.get("lifetime_subscriptions") or 0),
        "lifetime_favorited": int(api_d.get("lifetime_favorited") or 0),
        "tags": tags,
        "required_items": required_items,
        "steam_url": detail_url,
    }
    _DETAIL_CACHE[clean_id] = (now, detail)
    return detail


def search_workshop(query: str, page: int = 1) -> list[dict]:
    """Backward-compatible wrapper around browse_workshop."""
    res = browse_workshop(query=query, sort="textsearch", page=page)
    return res.get("items", [])


def _extract_wid_from_line(line: str) -> str:
    s = line.strip()
    if not s or s.startswith("#"):
        return ""
    if s.isdigit():
        return s
    m = re.search(r"[?&]id=(\d+)", s)
    return m.group(1) if m else ""


def get_manual_workshop_ids() -> list[str]:
    if not SOURCES_PATH.is_file():
        return []
    out: list[str] = []
    seen: set[str] = set()
    for ln in SOURCES_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
        wid = _extract_wid_from_line(ln)
        if wid and wid not in seen:
            seen.add(wid)
            out.append(wid)
    return out


def add_manual_workshop_ids(wids: list[str], titles: dict[str, str] | None = None) -> int:
    """Append Workshop IDs to workshop_sources.txt if not already present. Returns count added."""
    existing_lines = SOURCES_PATH.read_text(encoding="utf-8").splitlines() if SOURCES_PATH.is_file() else []
    existing_ids = {_extract_wid_from_line(ln) for ln in existing_lines}
    existing_ids.discard("")

    added = 0
    new_lines = list(existing_lines)
    for wid in wids:
        w = str(wid).strip()
        if not w.isdigit() or w in existing_ids:
            continue
        existing_ids.add(w)
        title = (titles or {}).get(w, "").strip()
        comment = f"  # {title}" if title else ""
        new_lines.append(f"https://steamcommunity.com/sharedfiles/filedetails/?id={w}{comment}")
        added += 1

    if added > 0:
        SOURCES_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return added


def remove_manual_workshop_ids(wids: list[str]) -> int:
    """Remove specified Workshop IDs from workshop_sources.txt. Returns count removed."""
    if not SOURCES_PATH.is_file():
        return 0
    target = {str(w).strip() for w in wids if str(w).strip().isdigit()}
    if not target:
        return 0

    lines = SOURCES_PATH.read_text(encoding="utf-8").splitlines()
    kept: list[str] = []
    removed = 0
    for ln in lines:
        wid = _extract_wid_from_line(ln)
        if wid and wid in target:
            removed += 1
            continue
        kept.append(ln)

    if removed > 0:
        SOURCES_PATH.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
    return removed
