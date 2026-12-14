# L4D2 Cold Map Library — Remote Web Console (Linux)

[中文](README.md) | **English**

A browser-based control panel for a *Left 4 Dead 2* dedicated server that keeps third-party maps
in a cold library on a separate disk and mounts them on demand via symlinks.

> **Fork notice** — This project is a derivative of
> **[CHN-WolF/l4d2_ondemand_maps](https://github.com/CHN-WolF/l4d2_ondemand_maps)**.
> Upstream provides the cold-loading concept, VPK parsing / campaign grouping,
> `ondemand_maps.cfg` generation, Workshop download logic, the SourceMod plugin and the
> PyWebView desktop UI. This fork adds **Linux support**, a **standalone web console**,
> library management, upload ingestion with integrity checks, A2S status, remote map
> switching, online renaming and a read-only guest mode.

## Features

- **Web-only management** — one Python process, standard library only, no desktop/RDP.
- **Cold library browser** — campaigns, VPK parts, sizes, mtimes, source; search, sort, multi-part drawer.
- **Drop-and-ingest** — `.vpk` / `.zip` / `.tar.gz` / `.tgz` in `addons/` are validated (60 s settle window,
  open-handle check, VPK structure check, archive CRC) and moved into the library automatically;
  broken uploads go to `_quarantine/` instead of being indexed.
- **Remote map switch** — pick a chapter in the UI; the plugin mounts the campaign and issues `changelevel`
  without kicking players.
- **Online rename** — rename a campaign's display name (writes `chi/missions.phrases.txt` and syncs
  `ondemand_maps.cfg`) or rename VPK files safely (multi-part aware).
- **Server status (A2S)** — players, max players, current map, chapter index/total, player list;
  auto-detects the UDP bind address from `/proc/net/udp` when the configured one does not answer.
- **Guest mode** — a separate read-only page plus a server-side allowlist.
- **Audit log with client IP**, disk quota guard, helper heartbeat diagnostics.

## Requirements

- Linux (Ubuntu 20.04+ / Debian 11+), Python **3.10+** (stdlib only), `screen`
- L4D2 dedicated server (`srcds_linux`) + SourceMod **1.11+**
- A separate disk/mount for the cold library is strongly recommended

## Quick start

```bash
git clone https://github.com/liziman597/l4d2-ondemand-coldlib-web.git
cd l4d2-ondemand-coldlib-web
bash scripts/setup_linux.sh                  # checks env, creates dirs, writes config.json
vim ondemand_tools/config.json               # set left4dead2_dir / library_root / srcds_screen_session
cp -a addons/sourcemod/plugins/l4d2_ondemand_maps.smx \
      "/path/to/left4dead2/addons/sourcemod/plugins/"
cd ondemand_tools && python3 web_server.py --selftest
screen -dmS l4d2_helper python3 junction_helper.py --follow-srcds
screen -dmS l4d2_web    python3 web_server.py --port 8765
```

Open `http://<server>:8765` and use the password printed in the startup banner.

Full instructions: [docs/部署说明.md](docs/部署说明.md) · Operations & troubleshooting: [docs/运维手册.md](docs/运维手册.md)
(Chinese; the code and UI strings are Chinese-first).

## Architecture

`web_server.py` (HTTP/RPC/SSE) → spawns `sync_workshop_maps.py` for indexing, talks to
`junction_helper.py` over file IPC (`req.txt` / `res.txt` / `mounted.txt` / `heartbeat.txt`),
which repoints `addons/workshop` to a campaign directory inside the cold library.
The SourceMod plugin (`l4d2_ondemand_maps.smx`) drives the mount before `changelevel`.

## Tests

```bash
python tests/run_all.py -v     # 118 tests
```

## License

GPL-3.0. Third-party components and plugin authors are listed in [NOTICE.md](NOTICE.md).
When redistributing the compiled `.smx`, include the corresponding `.sp` sources (already shipped here).
