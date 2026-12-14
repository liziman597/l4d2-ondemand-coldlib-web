# NOTICE — 组件来源与第三方许可

本仓库按 GPL-3.0 分发（见 `LICENSE`）。下面逐项说明每个目录/文件的来源，
方便二次分发时履行署名义务。

## 1. 上游项目（二次开发基础）

| 项目 | 地址 | 在本仓库中的位置 |
|---|---|---|
| CHN-WolF / l4d2_ondemand_maps | https://github.com/CHN-WolF/l4d2_ondemand_maps | 见下表 |

上游仓库**未附带 LICENSE 文件**。本仓库保留其原始署名与文件头，并在此基础上以 GPL-3.0
分发整体作品；若上游后续补充许可，请以其声明为准。

### 原样保留的上游文件（未修改）

| 文件 | 说明 |
|---|---|
| `ondemand_tools/steam_auth.py` | Steam 扫码登录、工坊 API 客户端 |
| `ondemand_tools/workshop_sources.txt` | 工坊合集/来源清单（可自行编辑） |
| `ondemand_tools/ui/index.html` | 桌面版 UI 骨架（Web 叠加层复用它） |
| `ondemand_tools/ui/app.js` | 桌面版 UI 逻辑（`window.pywebview.api` 被 Web 桥接层接管） |
| `ondemand_tools/ui/styles.css` | 桌面版 UI 样式 |
| `addons/sourcemod/scripting/include/ondemand_maps.inc` | 插件 Native 接口定义 |

### 经过修改的上游文件

| 文件 | 修改点 | 目的 |
|---|---|---|
| `ondemand_tools/sync_workshop_maps.py` | `ensure_hardlink()` / `is_process_running()` / `is_reparse_point()` / `repoint_junction()` / `remove_junction_to_empty_dir()` / `resolve_steamcmd_exe()` 增加 `os.name != "nt"` 分支；开启/关闭冷模式时允许 srcds 运行 | Linux 下用相对软链接替代 NTFS 硬链接/Junction，用 `/proc` 检测 `srcds_linux` |
| `ondemand_tools/junction_helper.py` | 以同协议重写为跨平台实现（Linux symlink + `/proc` 进程检测 + `flock` 单实例；Windows 保留 mutex + `mklink /J`） | 让守护进程能在 Linux 正常工作，IPC 协议与插件保持一致 |
| `addons/sourcemod/scripting/l4d2_ondemand_maps.sp` | 与上游 `v1.0.0` 相同（随仓库提供以配对 `.smx`） | GPL 合规：分发 `.smx` 必须附带源码 |

## 2. 本仓库新增

| 路径 | 说明 |
|---|---|
| `ondemand_tools/web_server.py` | 入口 |
| `ondemand_tools/l4d2_web/**` | Web 后端（17 个模块） |
| `ondemand_tools/ui/login.html`、`ui/guest.html`、`ui/overlay/**` | 登录页、游客页、前端叠加层 |
| `docs/**`、`tests/**`、`scripts/**` | 文档、测试、安装脚本 |

## 3. 第三方插件（可选）

| 文件 | 作者 / 来源 | 许可说明 |
|---|---|---|
| `addons/sourcemod/scripting/l4d2_acs.sp` | **Rikka** — Automatic Campaign Switcher for L4D2（最早由 Chris Pringle 开发） | SourceMod 插件生态，按 GPL-3.0 分发；本仓库仅提供**修改后的源码**，不含其编译产物 |
| `addons/sourcemod/scripting/l4d2_mm_adminmenu.sp` | **Rikka0w0** — L4D2 MissionManager AdminMenu（AlliedMods 主题 308708） | 同上 |

这两个插件依赖上游 `l4d2_mission_manager` 及其 include，本仓库不包含该依赖，也不分发它们的 `.smx`。
需要菜单集成时请自行安装 `l4d2_mission_manager`，再用 SourceMod 1.11+ 的 `spcomp` 编译。

## 4. 运行时依赖

- **Python 3.10+ 标准库**：无第三方 pip 包。
- **SourceMod 1.11+**：提供 `sourcemod.inc`、`sdktools` 等，插件运行环境。
- **screen**：文档示例中的进程托管工具，可替换为 systemd/tmux。

## 5. 数据与商标

- *Left 4 Dead 2* 及相关素材归 Valve Corporation 所有。本仓库不包含任何游戏本体素材。
- 冷库中的地图 VPK 由玩家/工坊作者提供，请遵守各自的授权。
