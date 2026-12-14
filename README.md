# L4D2 冷库 · 远程 Web 管理台（Linux）

> **`l4d2-ondemand-web`** —— 给 *Left 4 Dead 2* 第三方地图**按需冷加载**系统做的浏览器端控制台：
> 云硬盘冷库 + 软链接瞬时挂载 + SourceMod 联动，全部操作在网页里完成。

[![Platform](https://img.shields.io/badge/Platform-Linux%20(Ubuntu%2FDebian)-FCC624?style=flat-square&logo=linux&logoColor=black)](#环境要求)
[![Python](https://img.shields.io/badge/Python-3.10%2B%20stdlib%20only-3776AB?style=flat-square&logo=python&logoColor=white)](#环境要求)
[![UI](https://img.shields.io/badge/UI-Vanilla%20JS%20(no%20build)-C96442?style=flat-square)](#技术栈)
[![SourceMod](https://img.shields.io/badge/SourceMod-1.11%2B-2E9B5F?style=flat-square)](#插件与-gpl-3-0-说明)
[![Tests](https://img.shields.io/badge/tests-123%20passed-2E9B5F?style=flat-square)](#开发与测试)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue?style=flat-square)](#许可证)

---

## 致谢与项目来源

本项目是 **[CHN-WolF/l4d2_ondemand_maps](https://github.com/CHN-WolF/l4d2_ondemand_maps)**（Windows 桌面版冷库 / 创意工坊管理器）的**二次开发扩展**，不是从零开始的独立项目：

- **上游提供的基础能力**：VPK 解析与战役分组、`ondemand_maps.cfg` 生成、工坊下载与更新检测、Steam 扫码登录、NTFS Junction 冷加载思路、SourceMod 插件与 Native 接口、原版 PyWebView 桌面前端（本项目的网页叠加层仍复用它）。
- **本仓库新增/重写的能力**：
  1. **Linux 适配**（`junction_helper.py` 软链接挂载、`sync_workshop_maps.py` 的 Linux 链接/进程检测分支）；
  2. **纯浏览器远程控制台**（`web_server.py` + `l4d2_web/`，不再依赖桌面环境）；
  3. **冷库可视化管理**（战役/分卷/体积/时间/来源、搜索排序、多卷抽屉）；
  4. **上传自动收纳与完整性校验**（静默窗口、句柄检测、VPK 结构校验、zip/tgz 解压、隔离区）；
  5. **A2S 服务器状态查询**（人数/地图/第几关/玩家列表，含本机地址自动探测）；
  6. **远程换图**（选章节 → `sm_od_map` → `changelevel` 无感过图）；
  7. **在线改名与 VPK 安全重命名**（同步翻译文件与 `ondemand_maps.cfg`）；
  8. **游客只读模式**（独立页面 + 后端白名单）；
  9. **操作审计与 IP 追溯**、冷库磁盘监控、守护进程健康诊断。

> 上游仓库未声明 LICENSE；本仓库新增代码与上游代码一并以 **GPL-3.0** 分发，以兼容其所依赖的 SourceMod（GPL-3.0）插件生态。组件级来源见 [NOTICE.md](NOTICE.md)。

---

## 这个项目解决什么问题

L4D2 服务端装了上百张三方图后会出现三个连锁问题：开服扫描慢、切换地图时 I/O 超时炸服、系统盘被 VPK 塞满。

冷加载方案把三方图统一放到**云硬盘冷库**，`addons/workshop` 平时只指向空目录；玩家选图时由 SourceMod 插件通知守护进程，**毫秒级改软链接**指向对应战役目录，再刷新引擎路径换图。地图文件全程不复制、不重复占空间。

本仓库补上最后一环：**不用登录服务器、不用开桌面软件，在浏览器里就能管图、换图、看状态**。

## 核心特性

| # | 特性 | 说明 |
|---|---|---|
| 1 | **纯 Web 远程管理** | 浏览器打开即用，服务端只跑一个 Python 进程（零第三方依赖），不需要 RDP / PyWebView / 桌面环境 |
| 2 | **冷库可视化管理** | 战役名（中英）、关卡数、VPK 分卷明细、总体积、修改时间、来源（手动/工坊）一屏呈现；支持搜索、表头排序、多卷筛选、展开分卷抽屉 |
| 3 | **上传即入库** | 往 `addons/` 丢 `.vpk` / `.zip` / `.tar.gz` / `.tgz` 就自动收纳：60 秒静默窗口 → 句柄检测 → VPK 结构校验 → 解压（只取 VPK，校验 CRC）→ 建库并热重载插件 |
| 4 | **残件不会入库** | 截断/半成品文件判定为损坏后移入 `<冷库>/_quarantine/`，日志写明原因；包内无 VPK 的压缩包移入 `_archives/` 留档 |
| 5 | **远程换图** | 冷库列表点「换图」→ 选章节（默认第 1 章）→ 插件生成带序号的挂载请求 → 守护进程挂载 → `changelevel`，**在服玩家无感过图** |
| 6 | **在线改名 / 重命名** | 直接改战役中文显示名（写入 `chi/missions.phrases.txt` 并同步 `ondemand_maps.cfg` 与游戏内菜单）；VPK 文件名安全重命名（含多分卷 `_dir.vpk` 联动） |
| 7 | **服务器信息** | A2S 查询人数/上限/当前地图/第几关/玩家列表；地址填错或 srcds 绑在 `127.0.1.1` 时自动从 `/proc/net/udp` 探测正确地址 |
| 8 | **游客只读模式** | 登录页一键「游客访问」：独立页面，只能看冷库列表与服务器信息，后端白名单强制拒绝一切写操作，也看不到日志 |
| 9 | **审计与追溯** | 收纳/删除/改名/换图/设置变更全部落盘 `web_operations.log`，每条记录带操作人 IP（后台任务记 `system`） |
| 10 | **磁盘防爆盘** | 双磁盘容量条 + 安全保留阈值拦截，下载/解压前先校验剩余空间，避免写满云硬盘或系统盘 |
| 11 | **工坊管理** | 保留上游的工坊浏览、搜索、订阅/退订、批量下载、更新检测与本地缓存清理 |
| 12 | **健康诊断** | 顶部实时显示守护进程心跳（在线/离线/心跳多久前）、当前挂载战役中文名；`--selftest` 一条命令输出全部依赖与 A2S 诊断 |

## 系统架构

```text
                    ┌──────────────────────────────┐
  浏览器 ──HTTP──▶  │  web_server.py (Python 3.10+) │
  (管理员/游客)      │  l4d2_web/ : 17 个模块        │
                    └───────┬──────────────┬───────┘
                            │ 子进程        │ 文件 IPC
                            ▼              ▼
        ┌───────────────────────┐   ┌──────────────────────────────┐
        │ sync_workshop_maps.py │   │ addons/sourcemod/data/       │
        │ 扫 VPK / 建软链接 /   │   │   ondemand_maps/             │
        │ 生成 ondemand_maps.cfg│   │   req.txt / res.txt          │
        └───────────┬───────────┘   │   mounted.txt / heartbeat.txt│
                    │               └──────────────┬───────────────┘
                    ▼                              ▼
        ┌───────────────────────┐   ┌──────────────────────────────┐
        │ 冷库（云硬盘）        │   │ junction_helper.py（守护进程）│
        │ _manual_cache/        │◀──│ 监听 req.txt → 改 addons/    │
        │ _workshop_cache/      │   │ workshop 软链接 → 回写 res.txt│
        │ _empty/ <campaign>/   │   └──────────────┬───────────────┘
        └───────────────────────┘                  │
                                                   ▼
                                        srcds_linux + SourceMod
                                        (l4d2_ondemand_maps.smx)
```

三个进程职责：`srcds_linux`（游戏本体）、`junction_helper.py`（挂载守护，2 秒写一次心跳）、`web_server.py`（网页控制台）。三者独立，重启网页不影响游戏。

## 目录结构

```text
.
├── ondemand_tools/              # 部署到服务端的全部代码（整体拷贝即可）
│   ├── web_server.py            # 入口：参数、装配、启动
│   ├── l4d2_web/                # 后端（一个功能一个文件）
│   │   ├── config.py            #   路径 / config.json / 默认值
│   │   ├── auth.py              #   密码会话 / 游客 token
│   │   ├── httpapp.py           #   HTTP 路由（薄层）
│   │   ├── rpc.py               #   RPC 方法表 + 游客白名单
│   │   ├── events.py            #   SSE 事件总线
│   │   ├── oplog.py             #   审计日志（含操作 IP）
│   │   ├── translations.py      #   翻译索引（热读取）
│   │   ├── phrases.py           #   改名 / 词条补全 / 同步 cfg
│   │   ├── coldlib.py           #   冷库扫描 / 删除 / 重命名 / 换图
│   │   ├── ingest.py            #   自动收纳（静默窗口/句柄/隔离区）
│   │   ├── vpkcheck.py          #   VPK 结构完整性校验
│   │   ├── archives.py          #   zip / tar.gz 解压取 VPK
│   │   ├── mapindex.py          #   地图 → 战役 / 关卡
│   │   ├── serverquery.py       #   A2S 查询 + 绑定地址探测
│   │   ├── workshop.py          #   工坊账号 / 订阅 / 清理
│   │   ├── disk.py              #   磁盘容量
│   │   └── tasks.py             #   子进程任务 / screen 指令
│   ├── ui/                      # 前端
│   │   ├── index.html app.js styles.css   # 上游桌面版 UI（原样保留，叠加层复用）
│   │   ├── login.html guest.html          # 登录页 / 游客页
│   │   └── overlay/                       # 我们的叠加层：一个功能一个文件
│   ├── sync_workshop_maps.py    # 上游脚本（已加 Linux 软链接/进程检测分支）
│   ├── junction_helper.py       # 挂载守护（Linux 软链接 / Windows Junction）
│   ├── steam_auth.py            # 上游 Steam 登录与工坊 API
│   ├── workshop_sources.txt     # 上游工坊合集清单（可自定义）
│   └── config.example.json      # 配置模板（首次运行会生成 config.json）
├── addons/sourcemod/            # 插件（GPL-3.0：.smx 与 .sp 源码同时提供）
│   ├── plugins/l4d2_ondemand_maps.smx
│   └── scripting/{l4d2_ondemand_maps,l4d2_acs,l4d2_mm_adminmenu}.sp + include/
├── docs/                        # 部署 / 运维 / 设计 / 配置 / FAQ
├── tests/                       # 123 项 unittest（自包含假环境）
├── scripts/setup_linux.sh       # 环境检查 + 建目录 + 生成 config.json
├── CHANGELOG.md
├── NOTICE.md                    # 组件来源与第三方许可
└── LICENSE                      # GPL-3.0
```

## 环境要求

| 项目 | 要求 | 说明 |
|---|---|---|
| 操作系统 | **Linux**（Ubuntu 20.04+ / Debian 11+ 验证） | 依赖 `/proc` 做句柄占用检测；Windows 仅能跑通单元测试，不保证服务端行为 |
| Python | **3.10+** | 只用标准库，无需 pip 安装任何包 |
| 游戏服务端 | L4D2 Dedicated Server（`srcds_linux`） | 需支持 `-port` 指定端口 |
| SourceMod | **1.11+** | 安装 `l4d2_ondemand_maps.smx` + `ondemand_maps.inc` 对应版本 |
| 进程托管 | `screen`（或 systemd 自行替换） | 文档以 `screen` 为例 |
| 磁盘 | 冷库建议独立云硬盘挂载点 | 地图体积大，系统盘会被撑爆 |
| 网络 | Web 端口（默认 8765）对外开放；A2S 走游戏 UDP 端口（默认 27013） | 同机查询可只监听内网 |

## 快速开始

```bash
# 1) 取代码
git clone https://github.com/liziman597/l4d2-ondemand-coldlib-web.git
cd l4d2-ondemand-coldlib-web

# 2) 环境检查（只读检查 + 建冷库目录 + 生成 config.json，不启动服务）
bash scripts/setup_linux.sh

# 3) 填配置：服务端路径 / 冷库路径 / 游戏 screen 会话名 / 游戏端口
vim ondemand_tools/config.json

# 4) 装插件（已附带编译好的 smx）
cp -a addons/sourcemod/plugins/l4d2_ondemand_maps.smx \
      "/root/Steam/steamapps/common/Left 4 Dead 2 Dedicated Server/left4dead2/addons/sourcemod/plugins/"

# 5) 自检（会打印目录、守护进程心跳、A2S 探测、翻译文件状态）
cd ondemand_tools && python3 web_server.py --selftest

# 6) 启动守护进程 + 网页控制台
screen -dmS l4d2_helper python3 junction_helper.py --follow-srcds
screen -dmS l4d2_web    python3 web_server.py --port 8765
```

浏览器打开 `http://<服务器IP>:8765`，用启动横幅里打印的密码登录。完整步骤（含冷模式开启、首次建库、验收清单）见 **[docs/部署说明.md](docs/部署说明.md)**。

## 配置说明

配置在 `ondemand_tools/config.json`，首次运行自动生成；`config.example.json` 是模板。关键项：

| 键 | 默认 | 说明 |
|---|---|---|
| `left4dead2_dir` | — | 服务端 `left4dead2` 目录 |
| `library_root` | — | 冷库根目录（建议独立云硬盘挂载点） |
| `web_password` | 自动生成 | 管理密码；也可用 `--password` 或环境变量 `L4D2_WEB_PASS` 指定 |
| `ingest_settle_seconds` | `60` | 文件连续静止多少秒才自动收纳（10–600） |
| `ingest_accept_archives` | `true` | 是否接收 zip / tar.gz / tgz |
| `ingest_quarantine_invalid` | `true` | 校验失败的残件移入 `_quarantine/` |
| `min_free_gb` | `3.0` | 防爆盘保留空间 |
| `server_query_host` | `auto` | A2S 查询地址；`auto` = 从 `/proc/net/udp` 自动探测 |
| `server_query_port` | `27013` | 游戏 UDP 端口 |
| `srcds_screen_session` | `l4d2` | **远程换图/重载插件要发送指令的 screen 会话名，必须与你的实际会话一致** |

完整说明见 **[docs/配置说明.md](docs/配置说明.md)**。

## 使用要点

- **冷库管理**：左侧导航「冷库地图管理」。搜索框支持战役名/目录 key/关卡名/VPK 文件名。
- **换图**：列表行点「换图」→ 选章节。需要守护进程在线、冷模式已开启。
- **改名**：点战役名旁「改名」，写 `chi/missions.phrases.txt` 并同步菜单；改完无需重启。
- **重读翻译**：手动编辑翻译文件后点一下，网页立即生效；要让游戏内菜单也变，再点「重建索引」。
- **游客**：把 `/guest` 链接发给朋友，只读，不能做任何修改。

## 插件与 GPL-3.0 说明

按 SourceMod 生态惯例（GPL-3.0），本仓库分发 `.smx` 时**同时提供对应 `.sp` 源码**：

| 文件 | 作者 | 说明 |
|---|---|---|
| `l4d2_ondemand_maps.sp` / `.smx` | WolF / Antigravity（上游） | 冷加载核心插件，提供 `sm_od_map` / `sm_od_status` / `sm_od_reload` / `sm_od_unload` 与 Native 接口 |
| `l4d2_acs.sp` | Rikka（Automatic Campaign Switcher） | **可选**。接入按需菜单、修复重复菜单；编译需上游 `l4d2_mission_manager` 等依赖，本仓库不含其 `.smx` |
| `l4d2_mm_adminmenu.sp` | Rikka0w0（MissionManager AdminMenu） | **可选**。管理员 `!admin` 选图接入冷库；同样需要 `l4d2_mission_manager` |

只装 `l4d2_ondemand_maps.smx` 就能使用冷加载与远程换图；两个可选插件用于把「玩家投票菜单 / 管理员菜单」也接进来。自行编译方法见 [docs/部署说明.md](docs/部署说明.md#编译可选插件)。

## 开发与测试

```bash
python tests/run_all.py -v
```

测试会在 `.tmp_tests/` 里拼一套「部署后等价目录」（服务端目录、冷库、翻译文件、IPC 目录），覆盖：
VPK 结构校验（截断/缺分卷）、压缩包解压与 CRC、收纳与隔离、静默窗口、地图关卡索引、A2S 报文解析、
游客权限白名单、改名与换图护栏、真实 HTTP 服务端到端冒烟。

前端不打包、不依赖 Node：`ui/overlay/*.js` 直接由服务端按顺序注入。新增一个前端功能 = 新建一个 js + 在
`l4d2_web/config.py` 的 `OVERLAY_SCRIPTS` 里加一行，不需要读整个工程。

## 常见问题

A2S 查不到、守护进程离线、翻译改名不生效、换图没反应、上传被隔离 —— 见 **[docs/常见问题.md](docs/常见问题.md)** 与 **[docs/运维手册.md](docs/运维手册.md)**。

## 版本

当前版本 **v2.4.0**（首个开源发布：Linux 适配 + 模块化 Web 控制台 + 123 项测试）。变更记录见 [CHANGELOG.md](CHANGELOG.md)。

## 许可证

[GPL-3.0](LICENSE)。上游组件、第三方插件的来源与许可见 [NOTICE.md](NOTICE.md)。
如果你二次分发，请保留作者署名，并在分发 `.smx` 时附上修改后的 `.sp` 源码。
