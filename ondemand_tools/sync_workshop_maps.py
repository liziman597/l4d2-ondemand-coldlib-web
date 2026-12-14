#!/usr/bin/env python3
"""
L4D2 On-Demand Map Library & Offline Steam Workshop Auto-Updater
- Checks & downloads Steam Workshop map updates/new items WITHOUT launching L4D2
  (Steam Web API direct CDN + automatic SteamCMD anonymous fallback).
- Reads maps from the user-selected client game directory (addons/ and addons/workshop/)
  and offline _workshop_cache WITHOUT modifying the client's addons folder.
- Groups single-part & multi-part third-party campaigns accurately using 5 signals:
  mission name, BSP-in-mission match, Steam creator + normalized title, addoninfo,
  and optional custom_groups.json overrides.
- Uses 0-byte Windows symlinks (软连接) inside C:\\L4D2_MapLibrary\\<campaign_key>\\
  so the server can load any campaign across drives without increasing disk usage.
- Generates <server_left4dead2_dir>\\addons\\sourcemod\\configs\\ondemand_maps.cfg.
- Supports 1-click reversible on-demand mode (--enable-cold-mode / --disable-cold-mode).
"""

import argparse
import ctypes
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
try:
    import winreg
except ImportError:
    winreg = None
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

OFFICIAL_MISSIONS = {
    "l4d2c1", "l4d2c2", "l4d2c3", "l4d2c4", "l4d2c5", "l4d2c6", "l4d2c7",
    "l4d2c8", "l4d2c9", "l4d2c10", "l4d2c11", "l4d2c12", "l4d2c13", "l4d2c14",
    "hospital", "garage", "smalltown", "airport", "farm", "river", "lighthouse",
    "credits", "campaign1", "campaign2", "campaign3", "campaign4", "campaign5",
    "campaign6", "campaign7", "campaign8", "campaign9", "campaign10", "campaign11",
    "campaign12", "campaign13", "campaign14",
}

WEAPON_ONLY_TAGS = {
    "pistol", "rifle", "shotgun", "smg", "sniper", "melee", "magnum",
    "ak47", "m16", "awp", "grenade launcher", "weapons", "survivors",
    "bill", "zoey", "louis", "francis", "nick", "rochelle", "coach", "ellis",
    "ui", "hud", "items",
}

CAMPAIGN_TAGS = {"campaigns", "co-op", "versus", "survival", "scavenge", "realism"}

FILE_ATTRIBUTE_REPARSE_POINT = 0x0400

API_FILE_DETAILS = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"
API_COLLECTION_DETAILS = "https://api.steampowered.com/ISteamRemoteStorage/GetCollectionDetails/v1/"


def log(msg: str) -> None:
    print(msg, flush=True)


def load_config() -> dict:
    cfg_path = Path(__file__).resolve().parent / "config.json"
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def resolve_steamcmd_exe(cfg: dict) -> Path:
    """Resolve steamcmd from either a file path or a directory path (Windows/Linux)."""
    raw = str(cfg.get("steamcmd_exe") or cfg.get("steamcmd_dir") or "").strip()
    if not raw:
        return Path("")
    p = Path(raw)
    if p.is_dir():
        for name in ("steamcmd.sh", "steamcmd.exe", "steamcmd"):
            candidate = p / name
            if candidate.is_file():
                return candidate
        return p / ("steamcmd.sh" if os.name != "nt" else "steamcmd.exe")
    return p


def resolve_client_l4d2_dir(cfg: dict) -> Path:
    """Resolve the client's left4dead2 directory without modifying it."""
    raw = str(cfg.get("client_left4dead2_dir") or "").strip()
    if raw:
        p = Path(raw)
        if (p / "left4dead2" / "addons").is_dir():
            return p / "left4dead2"
        return p
    raw_root = str(cfg.get("client_root") or "").strip()
    if raw_root:
        p = Path(raw_root)
        return p / "left4dead2" if (p / "left4dead2").is_dir() else p
    legacy_ws = str(cfg.get("steam_workshop_dir") or "").strip()
    if legacy_ws:
        p = Path(legacy_ws)
        if p.name.lower() == "workshop" and p.parent.name.lower() == "addons":
            return p.parent.parent
    return Path("")


def decode_text_bytes(raw: bytes) -> str:
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace")
    for enc in ("utf-8", "gb18030", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# =========================================================================
# Valve KeyValues Tokenizer & Parser
# =========================================================================

def tokenize_kv(text: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch in "{}":
            tokens.append(ch)
            i += 1
            continue
        if ch == '"':
            i += 1
            buf = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n and text[i + 1] in ('"', "\\", "n", "t"):
                    nxt = text[i + 1]
                    buf.append("\n" if nxt == "n" else ("\t" if nxt == "t" else nxt))
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            tokens.append("".join(buf))
            continue
        # Unquoted token
        start = i
        while i < n and text[i] not in ' \t\r\n{}"':
            if text[i] == "/" and i + 1 < n and text[i + 1] == "/":
                break
            i += 1
        tokens.append(text[start:i])
    return tokens


def parse_kv(text: str) -> list[tuple[str, object]]:
    """Parse Valve KeyValues into ordered list of (key, value_or_sublist)."""
    tokens = tokenize_kv(text)
    pos = 0
    n = len(tokens)

    def parse_block() -> list[tuple[str, object]]:
        nonlocal pos
        items: list[tuple[str, object]] = []
        while pos < n:
            tok = tokens[pos]
            if tok == "}":
                pos += 1
                break
            if tok == "{":
                pos += 1
                parse_block()
                continue
            key = tok
            pos += 1
            if pos >= n:
                break
            if tokens[pos] == "{":
                pos += 1
                sub = parse_block()
                items.append((key, sub))
            elif tokens[pos] == "}":
                continue
            else:
                val = tokens[pos]
                pos += 1
                items.append((key, val))
        return items

    return parse_block()


def kv_get_first(items: list[tuple[str, object]], key_lower: str):
    for k, v in items:
        if k.lower() == key_lower:
            return v
    return None


# =========================================================================
# VPK Reader (Fast Pure-Python Header + Targeted File Extraction)
# =========================================================================

@dataclass
class MissionParsed:
    name: str
    display_title: str
    chapters: list[tuple[str, str]]  # (map_bsp_stem, display_name)
    all_maps: set[str]
    modes: list[str]
    source_mission_file: str


@dataclass
class VpkInfo:
    path: Path
    source_kind: str  # "steam", "cache", "manual_cache", "manual_addons"
    workshop_id: str = ""
    size: int = 0
    bsps: set[str] = field(default_factory=set)
    missions: list[MissionParsed] = field(default_factory=list)
    addon_title: str = ""
    addon_author: str = ""
    addon_is_campaign: bool = False
    ws_title: str = ""
    ws_creator: str = ""
    ws_filename: str = ""
    ws_tags: list[str] = field(default_factory=list)


def parse_mission_text(text: str, mission_filename: str) -> MissionParsed | None:
    root = parse_kv(text)
    if not root:
        return None
    # Root section is usually "mission"
    body = None
    for k, v in root:
        if isinstance(v, list):
            body = v
            break
    if not isinstance(body, list):
        return None

    name_val = kv_get_first(body, "name")
    title_val = kv_get_first(body, "displaytitle")
    modes_val = kv_get_first(body, "modes")

    name = str(name_val).strip() if isinstance(name_val, str) else mission_filename
    display_title = str(title_val).strip() if isinstance(title_val, str) else name

    if not isinstance(modes_val, list):
        return None

    mode_chapters: dict[str, list[tuple[int, str, str]]] = {}
    all_maps: set[str] = set()
    modes_found: list[str] = []

    for mode_key, mode_body in modes_val:
        if not isinstance(mode_body, list):
            continue
        ml = mode_key.lower()
        chaps: list[tuple[int, str, str]] = []
        for idx_key, chap_body in mode_body:
            if not isinstance(chap_body, list):
                continue
            m = kv_get_first(chap_body, "map")
            if not isinstance(m, str) or not m.strip():
                continue
            map_stem = m.strip()
            if map_stem.lower().endswith(".bsp"):
                map_stem = map_stem[:-4]
            # Normalize path prefixes if any
            if "/" in map_stem or "\\" in map_stem:
                map_stem = map_stem.replace("\\", "/").split("/")[-1]
            disp = kv_get_first(chap_body, "displayname")
            disp_str = str(disp).strip() if isinstance(disp, str) and disp.strip() else map_stem
            try:
                order = int(idx_key)
            except ValueError:
                order = 999
            chaps.append((order, map_stem, disp_str))
            all_maps.add(map_stem.lower())
        if chaps:
            chaps.sort(key=lambda x: x[0])
            mode_chapters[ml] = chaps
            modes_found.append(ml)

    if not mode_chapters:
        return None

    preferred_order = ("coop", "realism", "versus", "survival", "scavenge")
    chosen = None
    for pref in preferred_order:
        if pref in mode_chapters:
            chosen = mode_chapters[pref]
            break
    if chosen is None:
        chosen = next(iter(mode_chapters.values()))

    chapters = [(m, d) for _, m, d in chosen]
    return MissionParsed(
        name=name,
        display_title=display_title,
        chapters=chapters,
        all_maps=all_maps,
        modes=modes_found,
        source_mission_file=mission_filename,
    )


def inspect_vpk(path: Path, source_kind: str, workshop_id: str = "") -> VpkInfo:
    info = VpkInfo(path=path, source_kind=source_kind, workshop_id=workshop_id)
    try:
        info.size = path.stat().st_size
    except OSError:
        return info

    try:
        with path.open("rb") as f:
            hdr = f.read(12)
            if len(hdr) < 12:
                return info
            sig, ver, tree_size = struct.unpack("<III", hdr)
            if sig != 0x55AA1234 or ver not in (1, 2):
                return info
            if ver == 2:
                f.seek(16, 1)
                header_size = 28
            else:
                header_size = 12
            data_base = header_size + tree_size
            tree = f.read(tree_size)

            pos = 0
            tlen = len(tree)

            def read_cstr() -> str:
                nonlocal pos
                end = tree.index(b"\x00", pos)
                s = tree[pos:end].decode("utf-8", errors="replace")
                pos = end + 1
                return s

            mission_entries: list[tuple[str, bytes, int, int, int]] = []
            addoninfo_entry = None

            while pos < tlen:
                ext = read_cstr()
                if not ext:
                    break
                ext_l = ext.lower()
                while True:
                    directory = read_cstr()
                    if not directory:
                        break
                    dir_l = directory.strip().lower()
                    while True:
                        fname = read_cstr()
                        if not fname:
                            break
                        crc, pb, arch, off, ln, term = struct.unpack_from("<IHHIIH", tree, pos)
                        pos += 18
                        preload = tree[pos:pos + pb] if pb else b""
                        pos += pb

                        if ext_l == "bsp" and dir_l == "maps":
                            info.bsps.add(fname.lower())
                        elif ext_l == "txt" and dir_l == "missions":
                            mission_entries.append((fname, preload, arch, off, ln))
                        elif ext_l == "txt" and dir_l == "" and fname.lower() == "addoninfo":
                            addoninfo_entry = (preload, arch, off, ln)

            def extract_bytes(preload: bytes, arch: int, off: int, ln: int) -> bytes:
                if ln == 0:
                    return preload
                if arch == 0x7FFF:
                    f.seek(data_base + off)
                    return preload + f.read(ln)
                return preload

            for m_fname, preload, arch, off, ln in mission_entries:
                raw = extract_bytes(preload, arch, off, ln)
                if raw:
                    parsed = parse_mission_text(decode_text_bytes(raw), m_fname)
                    if parsed and parsed.name.lower() not in OFFICIAL_MISSIONS:
                        info.missions.append(parsed)

            if addoninfo_entry is not None:
                raw = extract_bytes(*addoninfo_entry)
                if raw:
                    kv = parse_kv(decode_text_bytes(raw))
                    for _, v in kv:
                        if isinstance(v, list):
                            t = kv_get_first(v, "addontitle")
                            a = kv_get_first(v, "addonauthor")
                            c = kv_get_first(v, "addoncontent_campaign")
                            if isinstance(t, str):
                                info.addon_title = t.strip()
                            if isinstance(a, str):
                                info.addon_author = a.strip()
                            if isinstance(c, str) and c.strip() == "1":
                                info.addon_is_campaign = True
                            break
    except Exception as exc:
        log(f"  [WARN] Failed to parse VPK {path.name}: {exc}")

    return info


# =========================================================================
# SourceMod Translation Loader (Preserves Chinese Campaign/Chapter Names)
# =========================================================================

def load_sm_phrases(phrases_path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not phrases_path.is_file():
        return result
    try:
        text = decode_text_bytes(phrases_path.read_bytes())
        root = parse_kv(text)
        for _, v in root:
            if isinstance(v, list):
                for phrase_key, lang_body in v:
                    if not isinstance(lang_body, list):
                        continue
                    chi = kv_get_first(lang_body, "chi")
                    zho = kv_get_first(lang_body, "zho")
                    en = kv_get_first(lang_body, "en")
                    chosen = chi or zho or en
                    if isinstance(chosen, str) and chosen.strip():
                        result[phrase_key.strip().lower()] = chosen.strip()
                break
    except Exception:
        pass
    return result


# =========================================================================
# Steam Workshop API & Offline Downloader
# =========================================================================

def post_form_json(url: str, data: dict, timeout: int = 25) -> dict:
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={"User-Agent": "L4D2OnDemandSync/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def parse_workshop_sources(sources_file: Path) -> list[str]:
    ids: list[str] = []
    if not sources_file.is_file():
        return ids
    seen: set[str] = set()
    for raw_line in sources_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        m = re.search(r"[?&]id=(\d+)", line)
        if m:
            wid = m.group(1)
        elif re.fullmatch(r"\d{5,15}", line):
            wid = line
        else:
            continue
        if wid not in seen:
            seen.add(wid)
            ids.append(wid)
    return ids


def expand_collections(raw_ids: list[str]) -> tuple[list[str], int]:
    """Expand any Steam Workshop Collection IDs into their child item IDs."""
    if not raw_ids:
        return [], 0

    expanded: list[str] = []
    seen: set[str] = set()
    collections_expanded = 0

    for i in range(0, len(raw_ids), 50):
        batch = raw_ids[i:i + 50]
        post = {"collectioncount": len(batch)}
        for idx, cid in enumerate(batch):
            post[f"publishedfileids[{idx}]"] = cid
        try:
            resp = post_form_json(API_COLLECTION_DETAILS, post)
            details = resp.get("response", {}).get("collectiondetails", [])
        except Exception as exc:
            log(f"  [WARN] GetCollectionDetails failed: {exc}")
            details = []

        detail_by_id = {str(d.get("publishedfileid", "")): d for d in details}
        for cid in batch:
            d = detail_by_id.get(cid)
            children = d.get("children", []) if d and d.get("result") == 1 else []
            if children:
                collections_expanded += 1
                for child in children:
                    child_id = str(child.get("publishedfileid", ""))
                    if child_id and child_id not in seen:
                        seen.add(child_id)
                        expanded.append(child_id)
            else:
                if cid not in seen:
                    seen.add(cid)
                    expanded.append(cid)

    return expanded, collections_expanded


def query_workshop_details(ids: list[str]) -> dict[str, dict]:
    details: dict[str, dict] = {}
    unique_ids = sorted(set(i for i in ids if i.isdigit()))
    if not unique_ids:
        return details

    for i in range(0, len(unique_ids), 50):
        batch = unique_ids[i:i + 50]
        post = {"itemcount": len(batch)}
        for idx, wid in enumerate(batch):
            post[f"publishedfileids[{idx}]"] = wid
        try:
            resp = post_form_json(API_FILE_DETAILS, post, timeout=30)
            for item in resp.get("response", {}).get("publishedfiledetails", []):
                wid = str(item.get("publishedfileid", ""))
                if wid and item.get("result") == 1:
                    details[wid] = item
        except Exception as exc:
            log(f"  [WARN] Steam API batch {i}-{i + len(batch)} failed: {exc}")
    return details


def download_via_http(url: str, dest_path: Path, expected_size: int = 0) -> bool:
    tmp_path = dest_path.with_suffix(".vpk.part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "L4D2OnDemandSync/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp, tmp_path.open("wb") as out:
            total = expected_size or int(resp.headers.get("Content-Length", "0") or 0)
            downloaded = 0
            last_print = time.monotonic()
            while True:
                chunk = resp.read(262144)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                now = time.monotonic()
                if now - last_print >= 1.0:
                    if total > 0:
                        pct = min(100.0, downloaded * 100.0 / total)
                        print(f"\r    下载中: {downloaded / 1048576:.1f} / {total / 1048576:.1f} MB ({pct:.0f}%)", end="", flush=True)
                    else:
                        print(f"\r    下载中: {downloaded / 1048576:.1f} MB", end="", flush=True)
                    last_print = now
        print("\r    下载完成: " + f"{downloaded / 1048576:.1f} MB" + " " * 20, flush=True)
        if expected_size > 0 and downloaded != expected_size:
            log(f"    [WARN] Size mismatch: got {downloaded}, expected {expected_size}")
        os.replace(tmp_path, dest_path)
        return True
    except Exception as exc:
        print("", flush=True)
        log(f"    [ERR] Direct CDN download failed: {exc}")
        tmp_path.unlink(missing_ok=True)
        return False


def download_via_steamcmd(steamcmd_exe: Path, wid: str, dest_path: Path, stage_dir: Path) -> bool:
    if not str(steamcmd_exe) or not steamcmd_exe.is_file():
        log(f"    [ERR] 未配置有效的 SteamCMD 路径或找不到 steamcmd.exe: {steamcmd_exe or '(未设置)'}")
        return False
    stage_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(steamcmd_exe),
        "+force_install_dir", str(stage_dir),
        "+login", "anonymous",
        "+workshop_download_item", "550", wid,
        "+quit",
    ]
    log(f"    使用 SteamCMD 匿名回退下载 {wid} ...")
    res = subprocess.run(cmd, capture_output=False)
    if res.returncode != 0:
        log(f"    [ERR] SteamCMD exited with code {res.returncode}")
        return False

    item_dir = stage_dir / "steamapps" / "workshop" / "content" / "550" / wid
    if not item_dir.is_dir():
        # Sometimes steamcmd stores under its own directory
        alt_dir = steamcmd_exe.parent / "steamapps" / "workshop" / "content" / "550" / wid
        if alt_dir.is_dir():
            item_dir = alt_dir
        else:
            log(f"    [ERR] SteamCMD output folder not found for {wid}")
            return False

    candidates = list(item_dir.glob("*.vpk")) + list(item_dir.glob("*.bin"))
    if not candidates:
        log(f"    [ERR] No VPK/bin found in {item_dir}")
        return False

    src = max(candidates, key=lambda p: p.stat().st_size)
    # Verify VPK magic before accepting
    with src.open("rb") as f:
        magic = f.read(4)
    if magic != struct.pack("<I", 0x55AA1234):
        log(f"    [WARN] Downloaded file {src.name} is not a raw VPK (skipping).")
        return False

    shutil.move(str(src), str(dest_path))
    shutil.rmtree(item_dir, ignore_errors=True)
    return True


def is_likely_map_workshop_item(item: dict, explicit_ids: set[str], local_vpk: VpkInfo | None) -> bool:
    wid = str(item.get("publishedfileid", ""))
    if wid in explicit_ids:
        return True
    tags = {t.get("tag", "").lower() for t in item.get("tags", [])}
    if "campaigns" in tags:
        return True
    if local_vpk is not None and (local_vpk.bsps or local_vpk.missions or local_vpk.addon_is_campaign):
        return True
    # Pure weapon/survivor skin check
    if tags and (tags & WEAPON_ONLY_TAGS) and not (tags & CAMPAIGN_TAGS):
        return False
    if tags & CAMPAIGN_TAGS:
        return True
    title = item.get("title", "").lower()
    if any(k in title for k in ("part ", "part1", "part2", "part3", "part4", "content", "sfx", "musique", "music replacement", "materials")):
        return True
    # Large un-tagged Workshop items (>= 20MB) without weapon-only tags are usually map/asset packs
    if int(item.get("file_size", 0) or 0) >= 20 * 1024 * 1024 and not (tags & WEAPON_ONLY_TAGS):
        return True
    return False


# =========================================================================
# Steam Account & L4D2 (AppID 550) Workshop Subscription Reader
# =========================================================================

def find_steam_path(cfg: dict) -> Path | None:
    if winreg is not None:
        for reg_root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for subkey in (r"Software\Valve\Steam", r"Software\WOW6432Node\Valve\Steam"):
                try:
                    with winreg.OpenKey(reg_root, subkey) as k:
                        val, _ = winreg.QueryValueEx(k, "SteamPath")
                        p = Path(str(val))
                        if (p / "userdata").is_dir():
                            return p
                except OSError:
                    pass

    client_dir = resolve_client_l4d2_dir(cfg)
    # Typical: <Steam>/steamapps/common/Left 4 Dead 2/left4dead2
    for parent in client_dir.parents:
        if (parent / "userdata").is_dir():
            return parent

    default_steam = Path(r"C:\Program Files (x86)\Steam")
    if (default_steam / "userdata").is_dir():
        return default_steam
    return None


def list_steam_accounts(steam_path: Path | None) -> list[dict]:
    """Return Steam accounts that have userdata/<id>/ugc/550_subscriptions.vdf."""
    if steam_path is None or not (steam_path / "userdata").is_dir():
        return []

    users_meta: dict[str, dict] = {}
    loginusers_path = steam_path / "config" / "loginusers.vdf"
    if loginusers_path.is_file():
        try:
            kv = parse_kv(decode_text_bytes(loginusers_path.read_bytes()))
            for _, users_body in kv:
                if not isinstance(users_body, list):
                    continue
                for steamid64, ubody in users_body:
                    if not isinstance(ubody, list) or not str(steamid64).isdigit():
                        continue
                    acc_id = str(int(steamid64) - 76561197960265728)
                    users_meta[acc_id] = {
                        "account_id": acc_id,
                        "steamid64": str(steamid64),
                        "account_name": str(kv_get_first(ubody, "accountname") or ""),
                        "persona_name": str(kv_get_first(ubody, "personaname") or ""),
                        "most_recent": str(kv_get_first(ubody, "mostrecent") or "0") == "1",
                        "timestamp": int(kv_get_first(ubody, "timestamp") or 0),
                    }
        except Exception:
            pass

    accounts: list[dict] = []
    for child in (steam_path / "userdata").iterdir():
        if not child.is_dir() or not child.name.isdigit() or child.name == "0":
            continue
        sub_file = child / "ugc" / "550_subscriptions.vdf"
        if not sub_file.is_file():
            continue
        meta = users_meta.get(child.name, {
            "account_id": child.name,
            "steamid64": str(76561197960265728 + int(child.name)),
            "account_name": "",
            "persona_name": f"Account {child.name}",
            "most_recent": False,
            "timestamp": int(sub_file.stat().st_mtime),
        })
        meta["sub_file"] = str(sub_file)
        accounts.append(meta)

    accounts.sort(key=lambda a: (a.get("most_recent", False), a.get("timestamp", 0)), reverse=True)
    return accounts


def read_steam_subscriptions(steam_path: Path | None, account_id: str = "") -> tuple[dict | None, list[str]]:
    accounts = list_steam_accounts(steam_path)
    if not accounts:
        return None, []

    chosen = accounts[0]
    if account_id:
        for a in accounts:
            if a["account_id"] == account_id:
                chosen = a
                break

    sub_file = Path(chosen["sub_file"])
    ids: list[str] = []
    seen: set[str] = set()
    try:
        kv = parse_kv(decode_text_bytes(sub_file.read_bytes()))
        for _, root_body in kv:
            if not isinstance(root_body, list):
                continue
            for k, entry in root_body:
                if not isinstance(entry, list):
                    continue
                wid = str(kv_get_first(entry, "publishedfileid") or "").strip()
                if wid.isdigit() and wid not in seen:
                    seen.add(wid)
                    ids.append(wid)
    except Exception as exc:
        log(f"  [WARN] 读取 Steam 订阅文件失败 ({sub_file}): {exc}")

    return chosen, ids


# =========================================================================
# Title Normalization & 5-Signal Multi-Part Campaign Grouper
# =========================================================================

PART_STRIP_PATTERNS = [
    r"^【\s*map\s*】\s*",
    r"\[\s*part\s*[\divx]+(\s*(of|/)\s*[\divx]+)?\s*\]",
    r"\(\s*part\s*[\divx]+(\s*(of|/)\s*[\divx]+)?\s*\)",
    r"\[\s*\d+\s*(of|/)\s*\d+\s*\]",
    r"\(\s*\d+\s*(of|/)\s*\d+\s*\)",
    r"\bpart\s*[\divx]+(\s*(of|/)\s*[\divx]+)?\b",
    r"\b\d+\s*(of|/)\s*\d+\b",
    r"\(\s*required\s*sfx\s*\)",
    r"\(\s*for\s+streamers\s*\)",
    r"\(\s*fixed[^)]*\)",
    r"\(\s*fix\s*\)",
    r"\(\s*official\s*\)",
    r"\(\s*\d{4}\s*\)",
    r"\b(required\s*sfx|music\s*replacement|musique|materials?|textures?|models?|sounds?|content|addons?|assets?\s*&?\s*fixes?|epilogue|remastered|extended|beta|chapter\s*one|campaign|official|fix)\b",
    r"\bv\d+(\.\d+)*\b",
]
PART_STRIP_COMPILED = [re.compile(p, re.IGNORECASE) for p in PART_STRIP_PATTERNS]


def normalize_title_for_match(text: str) -> str:
    s = text or ""
    for rx in PART_STRIP_COMPILED:
        s = rx.sub(" ", s)
    # Keep CJK + ascii alnum
    s = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", " ", s).strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s


def clean_display_title(raw: str) -> str:
    s = (raw or "").replace("\r", " ").replace("\n", " ").replace('"', "'").strip()
    s = re.sub(r"^【\s*map\s*】\s*", "", s, flags=re.IGNORECASE)
    # Strip trailing part indicators for clean menu display
    s = re.sub(r"[\s\-:：]*(\(|\[)?\s*part\s*[\divx]+(\s*(of|/)\s*[\divx]+)?\s*(\)|\])?\s*$", "", s, flags=re.IGNORECASE)
    s = re.sub(r"[\s\-:：]*(\(|\[)\s*\d+\s*(of|/)\s*\d+\s*(\)|\])\s*$", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip(" -:_")
    return s[:96] if s else "Unknown Campaign"


def has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def make_safe_key(raw: str, used: set[str]) -> str:
    base = re.sub(r"[^a-zA-Z0-9_-]+", "_", (raw or "").lower()).strip("_-")
    if not base or not base[0].isalnum():
        base = "camp_" + base
    base = base[:48].rstrip("_-") or "campaign"
    key = base
    idx = 2
    while key in used:
        key = f"{base[:42]}_{idx}"
        idx += 1
    used.add(key)
    return key


@dataclass
class CampaignGroup:
    key: str
    mission_name: str
    display_title: str
    chapters: list[tuple[str, str]]
    all_maps: set[str]
    modes: list[str]
    vpks: list[VpkInfo] = field(default_factory=list)
    creators: set[str] = field(default_factory=set)
    norm_titles: set[str] = field(default_factory=set)
    filename_stems: set[str] = field(default_factory=set)
    addon_authors: set[str] = field(default_factory=set)


def build_campaign_groups(
    all_vpks: list[VpkInfo],
    custom_groups: dict[str, str],
    phrases_mission_name: dict[str, str],
    phrases_mission_title: dict[str, str],
    phrases_map_name: dict[str, str],
    phrases_map_display: dict[str, str],
) -> tuple[list[CampaignGroup], list[VpkInfo]]:
    """Group VPKs into CampaignGroup objects + list of skipped non-campaign VPKs."""

    # Step 1: Build campaign anchors from all VPKs carrying a non-official mission file.
    groups_by_mission: dict[str, CampaignGroup] = {}
    used_keys: set[str] = set()
    assigned_paths: set[Path] = set()

    def register_vpk_signals(grp: CampaignGroup, v: VpkInfo) -> None:
        if v not in grp.vpks:
            grp.vpks.append(v)
        assigned_paths.add(v.path)
        if v.ws_creator:
            grp.creators.add(v.ws_creator)
        for t in (v.ws_title, v.addon_title, v.path.stem):
            nt = normalize_title_for_match(t)
            if len(nt) >= 3:
                grp.norm_titles.add(nt)
        if v.ws_filename:
            stem = Path(v.ws_filename).stem.lower()
            stem = re.sub(r"[\d_\-]+$", "", stem)
            if len(stem) >= 4:
                grp.filename_stems.add(stem)
        if v.addon_author:
            grp.addon_authors.add(v.addon_author.strip().lower())

    for v in all_vpks:
        if not v.missions:
            continue
        # Prefer mission that has the most chapters
        primary_m = max(v.missions, key=lambda m: len(m.chapters))
        m_key = primary_m.name.lower()
        if m_key not in groups_by_mission:
            safe_k = make_safe_key(m_key, used_keys)
            grp = CampaignGroup(
                key=safe_k,
                mission_name=primary_m.name,
                display_title=primary_m.display_title,
                chapters=list(primary_m.chapters),
                all_maps=set(primary_m.all_maps),
                modes=list(primary_m.modes),
            )
            nt_m = normalize_title_for_match(primary_m.display_title)
            if len(nt_m) >= 3:
                grp.norm_titles.add(nt_m)
            nt_n = normalize_title_for_match(primary_m.name)
            if len(nt_n) >= 3:
                grp.norm_titles.add(nt_n)
            groups_by_mission[m_key] = grp
        else:
            grp = groups_by_mission[m_key]
            grp.all_maps.update(primary_m.all_maps)
            if len(primary_m.chapters) > len(grp.chapters):
                grp.chapters = list(primary_m.chapters)
            for md in primary_m.modes:
                if md not in grp.modes:
                    grp.modes.append(md)
        register_vpk_signals(grp, v)

    groups = list(groups_by_mission.values())
    groups_by_key = {g.key: g for g in groups}

    # Apply manual overrides first (custom_groups.json: {"<wid_or_filename>": "<mission_or_key>"})
    for v in all_vpks:
        if v.path in assigned_paths:
            continue
        override = custom_groups.get(v.workshop_id) or custom_groups.get(v.path.name)
        if override:
            target = groups_by_key.get(override.lower()) or groups_by_mission.get(override.lower())
            if target:
                register_vpk_signals(target, v)

    # Step 2: Match BSP-holding VPKs without mission files -> 100% exact BSP-in-mission match!
    for v in all_vpks:
        if v.path in assigned_paths or not v.bsps:
            continue
        best_grp = None
        best_overlap = 0
        for g in groups:
            overlap = len(v.bsps & g.all_maps)
            if overlap > best_overlap:
                best_overlap = overlap
                best_grp = g
        if best_grp is not None:
            register_vpk_signals(best_grp, v)

    # Step 3: Match remaining pure-asset companion parts (textures/models/sounds/scripts/Part X)
    unassigned = [v for v in all_vpks if v.path not in assigned_paths]
    skipped: list[VpkInfo] = []

    for v in unassigned:
        tags_l = {t.lower() for t in v.ws_tags}
        is_manual_map_part = v.path.name.startswith("【Map】")
        # Reject obvious weapon/character skin mods with no campaign tags and no BSP
        if not v.bsps and not is_manual_map_part and tags_l and (tags_l & WEAPON_ONLY_TAGS) and "campaigns" not in tags_l:
            skipped.append(v)
            continue

        cand_titles = []
        for raw_t in (v.ws_title, v.addon_title, v.path.stem):
            nt = normalize_title_for_match(raw_t)
            if len(nt) >= 3:
                cand_titles.append(nt)

        cand_stem = ""
        if v.ws_filename:
            cand_stem = re.sub(r"[\d_\-]+$", "", Path(v.ws_filename).stem.lower())

        best_grp = None
        best_score = 0

        for g in groups:
            score = 0
            # Signal A: Normalized title exact / substring / token match
            for ct in cand_titles:
                for gt in g.norm_titles:
                    if ct == gt:
                        score = max(score, 120)
                    elif len(gt) >= 5 and (ct.startswith(gt + " ") or gt.startswith(ct + " ") or (gt in ct and len(gt) >= 6)):
                        score = max(score, 85)
                    elif len(ct) >= 5 and ct in gt:
                        score = max(score, 75)
                    else:
                        ct_toks = {t for t in ct.split() if len(t) >= 3}
                        gt_toks = {t for t in gt.split() if len(t) >= 3}
                        if ct_toks and gt_toks:
                            common = ct_toks & gt_toks
                            if common:
                                ratio = len(common) / min(len(ct_toks), len(gt_toks))
                                if ratio >= 0.65 and (len(common) >= 2 or max(len(x) for x in common) >= 6):
                                    score = max(score, int(70 * ratio))

            # Signal B: Same Steam Workshop creator + shared token or filename prefix
            if v.ws_creator and v.ws_creator in g.creators:
                if cand_stem and len(cand_stem) >= 4 and any(
                    cand_stem.startswith(gs) or gs.startswith(cand_stem) for gs in g.filename_stems
                ):
                    score += 90
                elif score >= 35:
                    score += 40
                else:
                    # Check even short shared token for same creator
                    for ct in cand_titles:
                        for gt in g.norm_titles:
                            if set(ct.split()) & set(gt.split()):
                                score += 60
                                break
                        if score >= 60:
                            break

            # Signal C: Same addoninfo author + title overlap
            if v.addon_author and v.addon_author.strip().lower() in g.addon_authors and score >= 35:
                score += 25

            if score > best_score:
                best_score = score
                best_grp = g

        if best_grp is not None and best_score >= 55:
            register_vpk_signals(best_grp, v)
        else:
            skipped.append(v)

    # Step 4: Resolve clean bilingual campaign display titles & chapter names
    for g in groups:
        # Campaign title priority:
        # 1) SourceMod Chinese translation (missions_name / missions_displaytitle)
        # 2) CJK title from manual filename or Workshop title
        # 3) Mission DisplayTitle (unless it's a Valve #L4D360UI token or ugly)
        # 4) Workshop title
        m_name_l = g.mission_name.lower()
        m_title_l = g.display_title.lower()

        sm_zh = phrases_mission_name.get(m_name_l) or phrases_mission_title.get(m_title_l)
        ws_titles = [clean_display_title(v.ws_title) for v in g.vpks if v.ws_title]
        man_titles = [clean_display_title(v.path.stem) for v in g.vpks if "manual" in v.source_kind]

        cjk_candidate = next((t for t in man_titles if has_cjk(t)), None) or next((t for t in ws_titles if has_cjk(t)), None)
        en_base = clean_display_title(g.display_title)
        if en_base.startswith(("#", "$")) or len(en_base) < 2:
            en_base = ws_titles[0] if ws_titles else clean_display_title(g.mission_name)

        if sm_zh:
            if has_cjk(sm_zh) and not has_cjk(en_base) and en_base.lower() not in sm_zh.lower():
                g.display_title = clean_display_title(f"{sm_zh} ({en_base})")
            else:
                g.display_title = clean_display_title(sm_zh)
        elif cjk_candidate:
            if not has_cjk(en_base) and en_base.lower() not in cjk_candidate.lower() and len(cjk_candidate) < 42:
                g.display_title = clean_display_title(f"{cjk_candidate} ({en_base})")
            else:
                g.display_title = cjk_candidate
        else:
            g.display_title = en_base

        # Chapter display names
        resolved_chapters: list[tuple[str, str]] = []
        for idx, (map_stem, chap_disp) in enumerate(g.chapters, start=1):
            zh_chap = phrases_map_name.get(map_stem.lower()) or phrases_map_display.get(chap_disp.lower())
            if zh_chap:
                final_disp = clean_display_title(zh_chap)
            else:
                cd = clean_display_title(chap_disp)
                if cd.startswith(("#", "$")) or not cd:
                    cd = map_stem
                if not re.match(r"^\d+[\.\:\-\s]", cd):
                    final_disp = f"{idx}: {cd}"
                else:
                    final_disp = cd
            resolved_chapters.append((map_stem, final_disp))
        g.chapters = resolved_chapters

    groups.sort(key=lambda g: g.display_title.lower())
    return groups, skipped


# =========================================================================
# Cold Library Materializer (0-Byte NTFS Hardlinks) & Config Writer
# =========================================================================

class SymlinkPrivilegeError(RuntimeError):
    """Raised when cross-drive hardlink cannot be created without wasting disk space."""


def same_drive(p1: Path, p2: Path) -> bool:
    return os.path.splitdrive(str(p1.resolve()))[0].lower() == os.path.splitdrive(str(p2.resolve()))[0].lower()


def ensure_hardlink(src: Path, dst: Path) -> str:
    """Materialize a campaign entry inside the cold library.

    Windows: create a 0-byte NTFS hardlink (real file size for srcds.exe, 0 extra disk).
    Linux/macOS: create a **relative symlink** (works across drives, srcds_linux follows it).
    Returns 'linked' or 'unchanged'.
    """
    src_resolved = src.resolve()

    if os.name != "nt":
        try:
            if os.path.lexists(dst):
                if dst.is_symlink() and os.path.realpath(dst) == str(src_resolved):
                    return "unchanged"
                dst.unlink()
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.path.relpath(src_resolved, dst.parent), dst)
            return "linked"
        except OSError as exc:
            raise SymlinkPrivilegeError(f"创建软链接失败: {src_resolved} -> {dst} ({exc})") from exc

    if os.path.lexists(dst):
        # Replace any legacy .symlink files with real NTFS hardlinks so srcds.exe won't crash!
        if not dst.is_symlink():
            try:
                if os.path.samefile(src_resolved, dst):
                    return "unchanged"
            except OSError:
                pass
        dst.unlink()

    if not same_drive(src_resolved, dst):
        raise SymlinkPrivilegeError(
            f"无法跨盘创建零空间硬链接: {src_resolved} -> {dst}\n"
            "因为 L4D2 服务端 (srcds.exe) 加载 0 KB 文件软连接 (.symlink) 会闪退，"
            "请将「按需地图库」设置在与「客户端目录」相同的盘符下（例如客户端在 C 盘，图库也设在 C 盘），"
            "即可实现零空间占用且服务端稳定加载。"
        )

    os.link(src_resolved, dst)
    return "linked"


def kv_escape(s: str) -> str:
    return (s or "").replace("\\", "/").replace('"', "'").replace("\r", " ").replace("\n", " ").strip()


def write_ondemand_cfg(cfg_path: Path, groups: list[CampaignGroup]) -> None:
    lines = [
        "// Auto-generated by sync_workshop_maps.py — DO NOT EDIT MANUALLY",
        f"// Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Campaigns: {len(groups)}",
        '"OnDemandMaps"',
        "{",
    ]
    for g in groups:
        lines.append(f'\t"{kv_escape(g.key)}"')
        lines.append("\t{")
        lines.append(f'\t\t"display"\t\t"{kv_escape(g.display_title)}"')
        lines.append(f'\t\t"mission"\t\t"{kv_escape(g.mission_name)}"')
        lines.append(f'\t\t"gamemodes"\t\t"{kv_escape(",".join(g.modes))}"')
        lines.append('\t\t"chapters"')
        lines.append("\t\t{")
        for idx, (map_stem, chap_disp) in enumerate(g.chapters, start=1):
            lines.append(f'\t\t\t"{idx}"')
            lines.append("\t\t\t{")
            lines.append(f'\t\t\t\t"map"\t\t"{kv_escape(map_stem)}"')
            lines.append(f'\t\t\t\t"display"\t"{kv_escape(chap_disp)}"')
            lines.append("\t\t\t}")
        lines.append("\t\t}")
        lines.append("\t}")
    lines.append("}")
    lines.append("")

    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg_path.with_suffix(".cfg.tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    os.replace(tmp, cfg_path)


# =========================================================================
# Cold Mode Enable / Disable (Reversible Junction + Manual Map Migration)
# =========================================================================

def is_process_running(image_name: str = "srcds.exe") -> bool:
    """Detect a running game server process on Windows (tasklist) or Linux (/proc)."""
    if os.name != "nt":
        pattern = image_name if image_name and "srcds" not in image_name.lower() else "srcds_linux"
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

    try:
        res = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/NH"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return image_name.lower() in res.stdout.lower()
    except Exception:
        return False


def is_reparse_point(path: Path) -> bool:
    """Windows: NTFS junction/reparse point. Linux: symlink."""
    if not os.path.lexists(path):
        return False
    if os.name != "nt":
        return Path(path).is_symlink()
    attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
    return attrs != 0xFFFFFFFF and bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)


def repoint_junction(junction_path: Path, target_dir: Path) -> None:
    """Point addons/workshop at target_dir (Windows junction / Linux symlink)."""
    if os.name != "nt":
        junction_path = Path(junction_path)
        if os.path.lexists(junction_path):
            if junction_path.is_symlink():
                junction_path.unlink()
            elif junction_path.is_dir():
                if any(junction_path.iterdir()):
                    raise RuntimeError(f"{junction_path} 不是软链接且非空，为防止误删已中止操作！")
                junction_path.rmdir()
            else:
                junction_path.unlink()
        junction_path.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(Path(target_dir).resolve(), junction_path)
        return

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if os.path.lexists(junction_path):
        if not is_reparse_point(junction_path):
            if junction_path.is_dir() and not any(junction_path.iterdir()):
                junction_path.rmdir()
            else:
                raise RuntimeError(f"{junction_path} 不是软链接/联接且非空，为防止误删已中止操作！")
        else:
            rm = subprocess.run(["cmd", "/c", "rmdir", str(junction_path)], capture_output=True, text=True, creationflags=flags)
            if rm.returncode != 0 and os.path.lexists(junction_path):
                raise RuntimeError(f"删除旧联接失败: {rm.stderr or rm.stdout}")
    mk = subprocess.run(["cmd", "/c", "mklink", "/J", str(junction_path), str(target_dir)], capture_output=True, text=True, creationflags=flags)
    if mk.returncode != 0:
        raise RuntimeError(f"创建新联接失败: {mk.stderr or mk.stdout}")


def remove_junction_to_empty_dir(junction_path: Path) -> None:
    """Remove workshop junction/symlink (if any) and leave a clean empty directory."""
    junction_path = Path(junction_path)
    if os.name != "nt":
        if os.path.lexists(junction_path) and junction_path.is_symlink():
            junction_path.unlink()
        junction_path.mkdir(parents=True, exist_ok=True)
        return

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if os.path.lexists(junction_path):
        if is_reparse_point(junction_path):
            rm = subprocess.run(["cmd", "/c", "rmdir", str(junction_path)], capture_output=True, text=True, creationflags=flags)
            if rm.returncode != 0 and os.path.lexists(junction_path):
                raise RuntimeError(f"删除旧联接失败: {rm.stderr or rm.stdout}")
    junction_path.mkdir(parents=True, exist_ok=True)


def is_manual_map_vpk(v: VpkInfo) -> bool:
    if v.bsps or v.missions:
        return True
    if v.path.name.startswith("【Map】"):
        return True
    return False


def migrate_manual_maps(addons_dir: Path, manual_cache_dir: Path, manifest_path: Path) -> int:
    manual_cache_dir.mkdir(parents=True, exist_ok=True)
    migrated: list[str] = []
    if manifest_path.is_file():
        try:
            migrated = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            migrated = []
    migrated_set = set(migrated)

    moved = 0
    for vpk in sorted(addons_dir.glob("*.vpk")):
        info = inspect_vpk(vpk, "manual_addons")
        if not is_manual_map_vpk(info):
            continue
        dst = manual_cache_dir / vpk.name
        log(f"  移入冷库: {vpk.name} ({info.size / 1048576:.1f} MB) -> {manual_cache_dir}")
        if dst.exists():
            dst.unlink()
        shutil.move(str(vpk), str(dst))
        if vpk.name not in migrated_set:
            migrated.append(vpk.name)
            migrated_set.add(vpk.name)
        moved += 1

    manifest_path.write_text(json.dumps(migrated, ensure_ascii=False, indent=2), encoding="utf-8")
    return moved


def restore_manual_maps(addons_dir: Path, manual_cache_dir: Path, manifest_path: Path) -> int:
    if not manifest_path.is_file():
        return 0
    try:
        migrated = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return 0

    restored = 0
    remaining = []
    for name in migrated:
        src = manual_cache_dir / name
        dst = addons_dir / name
        if src.is_file():
            log(f"  还原回 addons: {name}")
            if dst.exists():
                dst.unlink()
            shutil.move(str(src), str(dst))
            restored += 1
        else:
            remaining.append(name)

    if not remaining:
        manifest_path.unlink(missing_ok=True)
    else:
        manifest_path.write_text(json.dumps(remaining, ensure_ascii=False, indent=2), encoding="utf-8")
    return restored


# =========================================================================
# Main Pipeline
# =========================================================================

def run_sync(cfg: dict, do_download: bool, check_only: bool) -> int:
    tools_dir = Path(__file__).resolve().parent
    l4d2_dir = Path(cfg["left4dead2_dir"])
    client_l4d2_dir = resolve_client_l4d2_dir(cfg)
    client_addons_dir = client_l4d2_dir / "addons"
    steam_ws_dir = client_addons_dir / "workshop"
    lib_root = Path(cfg["library_root"])
    ws_cache_dir = lib_root / "_workshop_cache"
    manual_cache_dir = lib_root / "_manual_cache"
    empty_dir = lib_root / "_empty"
    steamcmd_stage = lib_root / "_steamcmd_stage"
    meta_cache_path = lib_root / "_meta_cache.json"
    custom_groups_path = tools_dir / "custom_groups.json"
    sources_file = tools_dir / "workshop_sources.txt"
    sm_cfg_path = l4d2_dir / "addons" / "sourcemod" / "configs" / "ondemand_maps.cfg"
    sm_trans_dir = l4d2_dir / "addons" / "sourcemod" / "translations"
    steamcmd_exe = resolve_steamcmd_exe(cfg)

    lib_root.mkdir(parents=True, exist_ok=True)
    ws_cache_dir.mkdir(parents=True, exist_ok=True)
    manual_cache_dir.mkdir(parents=True, exist_ok=True)
    empty_dir.mkdir(parents=True, exist_ok=True)

    meta_cache: dict[str, dict] = {}
    if meta_cache_path.is_file():
        try:
            meta_cache = json.loads(meta_cache_path.read_text(encoding="utf-8"))
        except Exception:
            meta_cache = {}

    custom_groups: dict[str, str] = {}
    if custom_groups_path.is_file():
        try:
            custom_groups = json.loads(custom_groups_path.read_text(encoding="utf-8"))
        except Exception:
            custom_groups = {}

    log("======================================================================")
    log("  L4D2 创意工坊离线更新 & 按需地图软连接图库同步工具")
    log(f"  客户端目录 (只读): {client_l4d2_dir}")
    log(f"  服务端目录       : {l4d2_dir}")
    log(f"  按需地图库 (软链): {lib_root}")
    log("======================================================================")

    # 1. Discover Workshop IDs from Steam local folder + _workshop_cache + workshop_sources.txt
    steam_local_vpks: dict[str, Path] = {}
    if steam_ws_dir.is_dir():
        for p in steam_ws_dir.glob("*.vpk"):
            if p.stem.isdigit():
                steam_local_vpks[p.stem] = p

    cached_vpks: dict[str, Path] = {}
    for p in ws_cache_dir.glob("*.vpk"):
        if p.stem.isdigit():
            cached_vpks[p.stem] = p

    raw_source_ids = parse_workshop_sources(sources_file)
    explicit_ids_list, coll_count = expand_collections(raw_source_ids)
    explicit_ids = set(explicit_ids_list)

    all_ws_ids = sorted(set(steam_local_vpks.keys()) | set(cached_vpks.keys()) | explicit_ids)
    log(f"[1/5] 已发现工坊条目: Steam本地 {len(steam_local_vpks)} | 离线缓存 {len(cached_vpks)} | 清单新增/合集展开 {len(explicit_ids)} (合集 {coll_count} 个)")

    # 2. Query Valve Steam Web API for latest metadata & update timestamps
    log(f"[2/5] 正在向 Steam Web API 查询 {len(all_ws_ids)} 个工坊条目的最新版本信息...")
    ws_details = query_workshop_details(all_ws_ids)
    log(f"      成功获取 {len(ws_details)} / {len(all_ws_ids)} 条工坊元数据。")

    # 3. Check for new or updated Workshop items
    pending_downloads: list[tuple[str, str, dict]] = []  # (wid, reason, detail)
    for wid in all_ws_ids:
        detail = ws_details.get(wid)
        if not detail:
            continue
        remote_updated = int(detail.get("time_updated", 0) or 0)
        remote_size = int(detail.get("file_size", 0) or 0)
        cached_p = cached_vpks.get(wid)
        steam_p = steam_local_vpks.get(wid)

        # Quick local VPK check only if needed to skip non-map weapon skins
        quick_local = None
        if cached_p is None and steam_p is not None and wid not in explicit_ids:
            tags = {t.get("tag", "").lower() for t in detail.get("tags", [])}
            if "campaigns" not in tags and (tags & WEAPON_ONLY_TAGS):
                continue

        if not is_likely_map_workshop_item(detail, explicit_ids, quick_local):
            continue

        if cached_p is not None and cached_p.is_file():
            rec = meta_cache.get(wid, {})
            rec_updated = int(rec.get("time_updated", 0) or 0)
            local_sz = cached_p.stat().st_size
            if rec_updated >= remote_updated and (remote_size == 0 or local_sz == remote_size):
                continue
            pending_downloads.append((wid, "工坊已更新", detail))
        elif steam_p is not None and steam_p.is_file():
            st = steam_p.stat()
            # Steam VPK is considered up-to-date if file size matches and mtime isn't clearly older than remote update
            if remote_size > 0 and st.st_size == remote_size and int(st.st_mtime) >= (remote_updated - 300):
                continue
            # Also if size matches AND Steam hasn't updated it since file creation (common when Steam preserves archive mtime),
            # only treat as update if size differs OR mtime is strictly older than remote_updated by >1 day!
            if remote_size > 0 and st.st_size == remote_size and int(st.st_mtime) >= (remote_updated - 86400):
                continue
            reason = "大小变化(已更新)" if (remote_size > 0 and st.st_size != remote_size) else "时间戳较新(已更新)"
            pending_downloads.append((wid, reason, detail))
        else:
            pending_downloads.append((wid, "新订阅/清单新增", detail))

    if pending_downloads:
        log(f"[3/5] 检测到 {len(pending_downloads)} 个工坊三方图需要下载/更新：")
        for wid, reason, d in pending_downloads:
            sz_mb = int(d.get("file_size", 0) or 0) / 1048576
            upd_str = datetime.fromtimestamp(int(d.get("time_updated", 0) or 0)).strftime("%Y-%m-%d")
            log(f"      - [{wid}] {d.get('title', '?')} ({sz_mb:.1f} MB, 更新于 {upd_str}) [{reason}]")

        if check_only:
            log("      (--check-only 仅检测模式，未执行下载。)")
            return 0

        if do_download:
            steam_ws_dir.mkdir(parents=True, exist_ok=True)
            ok_cnt = 0
            for idx, (wid, reason, d) in enumerate(pending_downloads, start=1):
                title = d.get("title", wid)
                file_url = d.get("file_url", "")
                exp_size = int(d.get("file_size", 0) or 0)
                dest = steam_ws_dir / f"{wid}.vpk"
                log(f"  ({idx}/{len(pending_downloads)}) 正在拉取 [{wid}] {title} ...")
                success = False
                if file_url:
                    success = download_via_http(file_url, dest, exp_size)
                if not success:
                    success = download_via_steamcmd(steamcmd_exe, wid, dest, steamcmd_stage)
                if success:
                    steam_local_vpks[wid] = dest
                    meta_cache[wid] = {
                        "time_updated": int(d.get("time_updated", 0) or 0),
                        "file_size": dest.stat().st_size,
                        "title": title,
                        "downloaded_at": int(time.time()),
                    }
                    ok_cnt += 1
            meta_cache_path.write_text(json.dumps(meta_cache, ensure_ascii=False, indent=2), encoding="utf-8")
            log(f"      下载/更新完成: {ok_cnt} / {len(pending_downloads)} 成功。")
        else:
            log("      (--no-download 模式：跳过网络下载，直接使用本地现有 VPK 建库。)")
    else:
        log("[3/5] 所有工坊三方图均为最新版本，无需下载。")
        if check_only:
            return 0

    # 4. Inspect VPKs & group multi-part campaigns
    log("[4/5] 正在解析全部 VPK 结构并自动合并多卷三方图...")
    active_vpks: list[VpkInfo] = []

    # Workshop VPKs: prefer client addons/workshop so client & server share one copy!
    for wid in all_ws_ids:
        chosen_path = None
        source_kind = ""
        if wid in steam_local_vpks and steam_local_vpks[wid].is_file():
            chosen_path = steam_local_vpks[wid]
            source_kind = "steam"
        elif wid in cached_vpks and cached_vpks[wid].is_file():
            chosen_path = cached_vpks[wid]
            source_kind = "cache"
        if chosen_path is None:
            continue

        info = inspect_vpk(chosen_path, source_kind, workshop_id=wid)
        d = ws_details.get(wid)
        if d:
            info.ws_title = (d.get("title", "") or "").replace("\r", " ").replace("\n", " ").strip()
            info.ws_creator = str(d.get("creator", ""))
            info.ws_filename = d.get("filename", "")
            info.ws_tags = [t.get("tag", "") for t in d.get("tags", [])]
        active_vpks.append(info)

    # Legacy _manual_cache VPKs (if any)
    for p in sorted(manual_cache_dir.glob("*.vpk")):
        active_vpks.append(inspect_vpk(p, "manual_cache"))

    # Client addons/*.vpk (read-only! NEVER modify client's addons folder)
    client_manual_count = 0
    if client_addons_dir.is_dir():
        for p in sorted(client_addons_dir.glob("*.vpk")):
            info = inspect_vpk(p, "client_manual")
            if is_manual_map_vpk(info):
                active_vpks.append(info)
                client_manual_count += 1
    log(f"      已读取客户端 addons 手动地图 VPK: {client_manual_count} 个（客户端目录保持只读不变）")

    phrases_mname = load_sm_phrases(sm_trans_dir / "missions_name.phrases.txt")
    phrases_mtitle = load_sm_phrases(sm_trans_dir / "missions_displaytitle.phrases.txt")
    phrases_map = load_sm_phrases(sm_trans_dir / "maps_map.phrases.txt")
    phrases_mdisp = load_sm_phrases(sm_trans_dir / "maps_displayname.phrases.txt")

    groups, skipped = build_campaign_groups(
        active_vpks, custom_groups, phrases_mname, phrases_mtitle, phrases_map, phrases_mdisp
    )

    # 5. Materialize C:\L4D2_MapLibrary\<campaign_key>\ using 0-byte Windows symlinks!
    log(f"[5/5] 正在构建按需软连接图库 ({len(groups)} 个战役) 并写入 ondemand_maps.cfg ...")
    expected_dirs: set[str] = set()
    link_stats = {"linked": 0, "unchanged": 0}
    valid_groups: list[CampaignGroup] = []

    for g in groups:
        if not g.vpks:
            continue

        camp_dir = lib_root / g.key
        camp_dir.mkdir(parents=True, exist_ok=True)
        expected_dirs.add(g.key)

        wanted_names: set[str] = set()
        for v in g.vpks:
            dst = camp_dir / v.path.name
            wanted_names.add(dst.name.lower())
            st = ensure_hardlink(v.path, dst)
            link_stats[st] += 1

        # Prune stale VPK links inside campaign dir
        for existing in camp_dir.glob("*.vpk"):
            if existing.name.lower() not in wanted_names:
                existing.unlink(missing_ok=True)

        valid_groups.append(g)

    # Clean up obsolete campaign directories (preserve reserved _* folders)
    for child in lib_root.iterdir():
        if child.is_dir() and not child.name.startswith(("_", ".")) and child.name not in expected_dirs:
            shutil.rmtree(child, ignore_errors=True)

    write_ondemand_cfg(sm_cfg_path, valid_groups)

    # Write detailed report
    report_lines = [
        f"L4D2 On-Demand Map Library Sync Report — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Client Dir (RO)     : {client_l4d2_dir}",
        f"Server Dir          : {l4d2_dir}",
        f"Library Dir (Symlink): {lib_root}",
        f"Total Campaigns     : {len(valid_groups)}",
        f"Total Chapters      : {sum(len(g.chapters) for g in valid_groups)}",
        f"Total VPKs Symlinked: {sum(len(g.vpks) for g in valid_groups)} (new symlinks: {link_stats['linked']}, unchanged: {link_stats['unchanged']})",
        f"Skipped Non-Campaign VPKs: {len(skipped)}",
        "",
        "=== CAMPAIGNS ===",
    ]
    for idx, g in enumerate(valid_groups, start=1):
        tot_mb = sum(v.size for v in g.vpks) / 1048576
        report_lines.append(
            f"{idx:3d}. [{g.key}] {g.display_title} | {len(g.chapters)} 关 | {len(g.vpks)} 个VPK ({tot_mb:.1f} MB) | 首关={g.chapters[0][0]}"
        )
        if len(g.vpks) > 1:
            for v in g.vpks:
                label = v.ws_title or v.path.name
                report_lines.append(f"       -> {v.path.name} ({v.size / 1048576:.1f} MB) [{label}]")

    report_lines.append("")
    report_lines.append("=== SKIPPED / NON-CAMPAIGN VPKs ===")
    for v in skipped:
        label = v.ws_title or v.path.name
        report_lines.append(f"  - {v.path.name} ({v.size / 1048576:.1f} MB) tags={v.ws_tags[:4]} title={label}")

    report_path = lib_root / "_sync_report.txt"
    report_path.write_text("\n".join(report_lines), encoding="utf-8", newline="\n")

    log("----------------------------------------------------------------------")
    log(f"同步完成！已入库 {len(valid_groups)} 张按需三方图（共 {sum(len(g.chapters) for g in valid_groups)} 个关卡）")
    log(f"  - 零空间软连接 (Symlink): 新建 {link_stats['linked']} | 已有 {link_stats['unchanged']}（跨盘可用，不占额外硬盘空间）")
    log(f"  - 跳过非战役/武器皮肤包: {len(skipped)} 个（详见 {report_path}）")
    log(f"  - 配置文件已更新: {sm_cfg_path}")
    log(f"  - 完整分组报告  : {report_path}")
    log("======================================================================")
    return 0


def inspect_subscriptions(cfg: dict, account_id: str = "", out_json: Path | None = None) -> int:
    """Read Steam account L4D2 (550) Workshop subscriptions, check update status, and optionally save JSON."""
    client_l4d2_dir = resolve_client_l4d2_dir(cfg)
    steam_ws_dir = client_l4d2_dir / "addons" / "workshop"
    lib_root = Path(cfg["library_root"])
    ws_cache_dir = lib_root / "_workshop_cache"
    meta_cache_path = lib_root / "_meta_cache.json"

    lib_root.mkdir(parents=True, exist_ok=True)
    ws_cache_dir.mkdir(parents=True, exist_ok=True)

    meta_cache: dict[str, dict] = {}
    if meta_cache_path.is_file():
        try:
            meta_cache = json.loads(meta_cache_path.read_text(encoding="utf-8"))
        except Exception:
            meta_cache = {}

    steam_path = find_steam_path(cfg)
    accounts = list_steam_accounts(steam_path)
    chosen_acc, sub_ids = read_steam_subscriptions(steam_path, account_id=account_id)
    sub_set = set(sub_ids)

    sources_file = Path(__file__).resolve().parent / "workshop_sources.txt"
    raw_manual_ids = parse_workshop_sources(sources_file)
    expanded_manual_ids, _ = expand_collections(raw_manual_ids)
    manual_set = set(expanded_manual_ids)

    steam_local_vpks: dict[str, Path] = {}
    if str(client_l4d2_dir) and steam_ws_dir.is_dir():
        for p in steam_ws_dir.glob("*.vpk"):
            if p.stem.isdigit():
                steam_local_vpks[p.stem] = p

    cached_vpks: dict[str, Path] = {}
    for p in ws_cache_dir.glob("*.vpk"):
        if p.stem.isdigit():
            cached_vpks[p.stem] = p

    all_ids = sorted(sub_set | manual_set | set(steam_local_vpks.keys()) | set(cached_vpks.keys()))
    acc_label = (
        f"{chosen_acc.get('persona_name') or chosen_acc.get('account_name')} ({chosen_acc['account_id']})"
        if chosen_acc else "未检测到本地 Steam 账号"
    )
    log("======================================================================")
    log(f"  Steam 账号: {acc_label}")
    log(f"  账号订阅条目: {len(sub_ids)} | 客户端本地工坊: {len(steam_local_vpks)} | 离线缓存: {len(cached_vpks)}")
    log(f"  正在向 Steam Web API 查询 {len(all_ids)} 个工坊条目的元数据与更新状态...")

    ws_details = query_workshop_details(all_ids)
    items: list[dict] = []
    cnt_missing = 0
    cnt_update = 0
    cnt_ok = 0

    for wid in all_ids:
        detail = ws_details.get(wid)
        if not detail:
            continue
        if not is_likely_map_workshop_item(detail, set(), None):
            continue

        remote_updated = int(detail.get("time_updated", 0) or 0)
        remote_size = int(detail.get("file_size", 0) or 0)
        title = (detail.get("title", "") or wid).replace("\r", " ").replace("\n", " ").strip()
        cached_p = cached_vpks.get(wid)
        steam_p = steam_local_vpks.get(wid)

        status = "ok"
        reason = "已最新"
        local_source = ""
        if cached_p is not None and cached_p.is_file():
            local_source = "离线缓存"
            rec = meta_cache.get(wid, {})
            rec_updated = int(rec.get("time_updated", 0) or 0)
            local_sz = cached_p.stat().st_size
            if not (rec_updated >= remote_updated and (remote_size == 0 or local_sz == remote_size)):
                status = "update"
                reason = "工坊已更新"
        elif steam_p is not None and steam_p.is_file():
            local_source = "客户端工坊"
            rec = meta_cache.get(wid, {})
            rec_updated = int(rec.get("time_updated", 0) or 0)
            st = steam_p.stat()
            if rec_updated >= remote_updated and (remote_size == 0 or st.st_size == remote_size):
                pass
            elif not (remote_size > 0 and st.st_size == remote_size and int(st.st_mtime) >= (remote_updated - 86400)):
                status = "update"
                reason = "大小变化(已更新)" if (remote_size > 0 and st.st_size != remote_size) else "时间戳较新(已更新)"
        else:
            local_source = "手动添加" if wid in manual_set else "仅账号订阅"
            status = "missing"
            reason = "未下载"

        if status == "missing":
            cnt_missing += 1
        elif status == "update":
            cnt_update += 1
        else:
            cnt_ok += 1

        items.append({
            "wid": wid,
            "title": title,
            "size": remote_size,
            "time_updated": remote_updated,
            "status": status,
            "reason": reason,
            "local_source": local_source,
            "subscribed": wid in sub_set,
            "manual": wid in manual_set,
        })

    # Sort pending items first (missing, then update, then ok), then by title
    order_map = {"missing": 0, "update": 1, "ok": 2}
    items.sort(key=lambda x: (order_map.get(x["status"], 9), x["title"].lower()))

    if out_json is not None:
        payload = {
            "account": chosen_acc,
            "accounts": accounts,
            "items": items,
        }
        out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    log(f"  扫描完成：共 {len(items)} 个地图/资源条目 | 未下载 {cnt_missing} | 可更新 {cnt_update} | 已最新 {cnt_ok}")
    log("======================================================================")
    return 0


def download_selected_ids(cfg: dict, target_ids: list[str]) -> int:
    """Download/update only the user-selected Workshop IDs directly into client addons/workshop."""
    clean_ids = [w.strip() for w in target_ids if w.strip().isdigit()]
    if not clean_ids:
        log("[提示] 未选择任何需要下载或更新的工坊地图 ID。")
        return 0

    client_l4d2_dir = resolve_client_l4d2_dir(cfg)
    lib_root = Path(cfg["library_root"])
    client_ws_dir = (client_l4d2_dir / "addons" / "workshop") if str(client_l4d2_dir) else (lib_root / "_workshop_cache")
    steamcmd_stage = lib_root / "_steamcmd_stage"
    meta_cache_path = lib_root / "_meta_cache.json"
    steamcmd_exe = resolve_steamcmd_exe(cfg)

    lib_root.mkdir(parents=True, exist_ok=True)
    client_ws_dir.mkdir(parents=True, exist_ok=True)

    meta_cache: dict[str, dict] = {}
    if meta_cache_path.is_file():
        try:
            meta_cache = json.loads(meta_cache_path.read_text(encoding="utf-8"))
        except Exception:
            meta_cache = {}

    log("======================================================================")
    log(f"  下载目标目录 (客户端与服务端共用): {client_ws_dir}")
    log(f"  正在获取 {len(clean_ids)} 个已勾选工坊地图的下载地址...")
    ws_details = query_workshop_details(clean_ids)

    ok_cnt = 0
    for idx, wid in enumerate(clean_ids, start=1):
        d = ws_details.get(wid, {})
        title = (d.get("title", wid) or wid).replace("\r", " ").replace("\n", " ").strip()
        file_url = d.get("file_url", "")
        exp_size = int(d.get("file_size", 0) or 0)
        dest = client_ws_dir / f"{wid}.vpk"
        log(f"  ({idx}/{len(clean_ids)}) 正在下载/更新 [{wid}] {title} ...")
        success = False
        if file_url:
            success = download_via_http(file_url, dest, exp_size)
        if not success:
            success = download_via_steamcmd(steamcmd_exe, wid, dest, steamcmd_stage)
        if success:
            meta_cache[wid] = {
                "time_updated": int(d.get("time_updated", 0) or 0),
                "file_size": dest.stat().st_size,
                "title": title,
                "downloaded_at": int(time.time()),
            }
            ok_cnt += 1

    meta_cache_path.write_text(json.dumps(meta_cache, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"  下载/更新完成: {ok_cnt} / {len(clean_ids)} 成功。请点击「重建索引」以生成软连接与地图列表。")
    log("======================================================================")
    return 0 if ok_cnt == len(clean_ids) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="L4D2 Offline Workshop Updater & On-Demand Symlink Map Library Builder")
    parser.add_argument("--no-download", action="store_true", help="Skip downloading updates; rebuild index from local VPKs only")
    parser.add_argument("--check-only", action="store_true", help="Only check which Workshop items have updates without downloading")
    parser.add_argument("--list-subscriptions-json", type=str, default="", help="Inspect Steam account subscriptions & write JSON status file")
    parser.add_argument("--account-id", type=str, default="", help="Steam 32-bit account ID for reading 550_subscriptions.vdf")
    parser.add_argument("--download-ids", type=str, default="", help="Comma-separated Workshop IDs to download/update")
    parser.add_argument("--enable-cold-mode", action="store_true", help="Build symlink map library & switch server workshop junction to _empty")
    parser.add_argument("--disable-cold-mode", action="store_true", help="Disable on-demand mode & clear server workshop junction (client addons untouched)")
    args = parser.parse_args()

    cfg = load_config()
    srv_str = str(cfg.get("left4dead2_dir") or "").strip()
    lib_str = str(cfg.get("library_root") or "").strip()
    if not lib_str:
        log("[错误] 尚未配置按需地图库路径 (library_root)，请先在界面中设置路径。")
        return 1
    if not args.list_subscriptions_json and not args.download_ids and not srv_str:
        log("[错误] 尚未配置服务端目录 (left4dead2_dir)，请先在界面中设置路径。")
        return 1

    l4d2_dir = Path(srv_str) if srv_str else Path("")
    addons_dir = l4d2_dir / "addons"
    workshop_junction = addons_dir / "workshop"
    lib_root = Path(lib_str)
    empty_dir = lib_root / "_empty"
    manual_cache_dir = lib_root / "_manual_cache"
    manifest_path = lib_root / "_migrated_manual.json"
    cold_marker = lib_root / ".cold_mode_enabled"

    try:
        if args.list_subscriptions_json:
            return inspect_subscriptions(cfg, account_id=args.account_id, out_json=Path(args.list_subscriptions_json))

        if args.download_ids:
            return download_selected_ids(cfg, args.download_ids.split(","))
        if args.disable_cold_mode:
            if is_process_running("srcds.exe"):
                if os.name == "nt":
                    log("[错误] 检测到 srcds.exe 正在运行！请先关闭服务器再执行关闭。")
                    return 1
                log("[提示] 检测到 srcds_linux 正在运行：Linux 下切换软链接是安全的，换图后生效。")
            log("=== 正在关闭按需加载模式 ===")
            cold_marker.unlink(missing_ok=True)
            remove_junction_to_empty_dir(workshop_junction)
            log(f"  已清理服务端 workshop 挂载点 -> {workshop_junction} (空目录，不关联客户端 addons)")
            if manifest_path.is_file():
                restored = restore_manual_maps(addons_dir, manual_cache_dir, manifest_path)
                log(f"  已还原历史迁移的手动地图包数量: {restored}")
            log("=== 已关闭按需加载模式！客户端 addons 文件夹未作任何改动。===")
            return 0

        if args.enable_cold_mode:
            if is_process_running("srcds.exe"):
                if os.name == "nt":
                    log("[错误] 检测到 srcds.exe 正在运行！请先关闭服务器再切换为按需加载模式。")
                    return 1
                log("[提示] 检测到 srcds_linux 正在运行：Linux 下切换软链接是安全的，换图后生效。")
            log("=== 正在开启按需加载模式 ===")
            lib_root.mkdir(parents=True, exist_ok=True)
            empty_dir.mkdir(parents=True, exist_ok=True)

            rc = run_sync(cfg, do_download=not args.no_download, check_only=False)
            if rc != 0:
                return rc

            repoint_junction(workshop_junction, empty_dir)
            cold_marker.write_text(f"enabled_at={datetime.now().isoformat()}\n", encoding="utf-8")
            log(f"  已切换服务端 workshop 挂载点 -> {empty_dir}")
            log("=== 按需加载模式已开启！客户端 addons 保持原样，服务端将在选图时通过软连接瞬时读取地图！===")
            return 0

        # Normal sync (safe, non-destructive: does NOT change junction or client addons)
        return run_sync(cfg, do_download=not args.no_download, check_only=args.check_only)
    except SymlinkPrivilegeError as exc:
        log(f"\n[权限不足] {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
