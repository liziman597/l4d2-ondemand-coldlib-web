#!/usr/bin/env bash
# L4D2 冷库 Web 控制台 — Linux 环境检查与初始化
#
# 只做三件事：检查依赖、创建冷库目录、生成 config.json。
# 不会启动任何服务，也不会改动游戏服文件（除非你显式传 --install-plugins）。
#
# 用法：
#   bash scripts/setup_linux.sh
#   SRV_DIR="/path/to/left4dead2" LIB_DIR="/mnt/cold_library" bash scripts/setup_linux.sh
#   bash scripts/setup_linux.sh --install-plugins
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOLS_DIR="$REPO_ROOT/ondemand_tools"
CONFIG="$TOOLS_DIR/config.json"
EXAMPLE="$TOOLS_DIR/config.example.json"
INSTALL_PLUGINS=0

usage() {
  cat <<'USAGE'
L4D2 冷库 Web 控制台 — Linux 环境检查与初始化

只做三件事：检查依赖、创建冷库目录、生成 config.json。
不会启动任何服务，也不会改动游戏服文件（除非显式传 --install-plugins）。

用法：
  bash scripts/setup_linux.sh
  SRV_DIR="/path/to/left4dead2" LIB_DIR="/mnt/cold_library" bash scripts/setup_linux.sh
  bash scripts/setup_linux.sh --install-plugins

可用环境变量：SRV_DIR、LIB_DIR、SCREEN_SESSION
USAGE
}

for arg in "$@"; do
  case "$arg" in
    --install-plugins) INSTALL_PLUGINS=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[ERR] 未知参数: $arg"; exit 2 ;;
  esac
done

info() { printf '[ OK ] %s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*"; }
fail() { printf '[FAIL] %s\n' "$*"; }

echo "=== 1/5 检查 Python ==="
PY="$(command -v python3 || true)"
if [ -z "$PY" ]; then
  fail "找不到 python3"; exit 1
fi
PY_VER="$("$PY" -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
PY_OK="$("$PY" -c 'import sys;print(1 if sys.version_info>=(3,10) else 0)')"
if [ "$PY_OK" != "1" ]; then
  fail "Python $PY_VER 版本过低，需要 3.10+"; exit 1
fi
info "python3 = $PY ($PY_VER)"

echo "=== 2/5 检查 screen ==="
if command -v screen >/dev/null 2>&1; then
  info "screen 已安装"
else
  warn "未安装 screen（可用 tmux/systemd 自行托管，命令见 docs/部署说明.md）"
fi

echo "=== 3/5 填入路径 ==="
DEF_SRV="/root/Steam/steamapps/common/Left 4 Dead 2 Dedicated Server/left4dead2"
SRV_DIR="${SRV_DIR:-}"
if [ -z "$SRV_DIR" ] && [ -t 0 ]; then
  read -r -p "服务端 left4dead2 目录 [$DEF_SRV]: " SRV_DIR
fi
SRV_DIR="${SRV_DIR:-$DEF_SRV}"

LIB_DIR="${LIB_DIR:-}"
if [ -z "$LIB_DIR" ] && [ -t 0 ]; then
  read -r -p "冷库目录（建议独立云硬盘挂载点） [/mnt/cold_library]: " LIB_DIR
fi
LIB_DIR="${LIB_DIR:-/mnt/cold_library}"

SCREEN_SESSION="${SCREEN_SESSION:-}"
if [ -z "$SCREEN_SESSION" ] && [ -t 0 ]; then
  read -r -p "游戏服 screen 会话名（screen -ls 里那个）[l4d2]: " SCREEN_SESSION
fi
SCREEN_SESSION="${SCREEN_SESSION:-l4d2}"

SRV_DIR="${SRV_DIR%/}"
LIB_DIR="${LIB_DIR%/}"

if [ -d "$SRV_DIR/addons" ]; then
  info "服务端目录存在：$SRV_DIR"
else
  warn "服务端目录下没有 addons/：$SRV_DIR（部署完成后再改 config.json 也可以）"
fi

echo "=== 4/5 创建冷库目录 ==="
mkdir -p "$LIB_DIR"/_manual_cache "$LIB_DIR"/_workshop_cache "$LIB_DIR"/_empty
info "已创建：$LIB_DIR/{_manual_cache,_workshop_cache,_empty}"

echo "=== 5/5 生成配置 ==="
if [ -f "$CONFIG" ]; then
  warn "config.json 已存在，未覆盖。如需重建：mv '$CONFIG' '$CONFIG.bak'"
else
  "$PY" - "$EXAMPLE" "$CONFIG" "$SRV_DIR" "$LIB_DIR" "$SCREEN_SESSION" <<'PYEOF'
import json, sys
example, target, srv, lib, session = sys.argv[1:6]
with open(example, encoding="utf-8") as fh:
    cfg = json.load(fh)
cfg["left4dead2_dir"] = srv
cfg["library_root"] = lib
cfg["srcds_screen_session"] = session
with open(target, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(cfg, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
PYEOF
  info "已生成 $CONFIG"
fi

if [ "$INSTALL_PLUGINS" = "1" ]; then
  echo "=== 额外：安装插件 ==="
  if [ -d "$SRV_DIR/addons/sourcemod/plugins" ]; then
    cp -a "$REPO_ROOT/addons/sourcemod/plugins/l4d2_ondemand_maps.smx" "$SRV_DIR/addons/sourcemod/plugins/" 2>/dev/null || true
    mkdir -p "$SRV_DIR/addons/sourcemod/scripting/include"
    cp -a "$REPO_ROOT/addons/sourcemod/scripting/include/ondemand_maps.inc" "$SRV_DIR/addons/sourcemod/scripting/include/" 2>/dev/null || true
    info "插件已复制（重启游戏服或 sm plugins load l4d2_ondemand_maps 生效）"
  else
    warn "找不到 $SRV_DIR/addons/sourcemod/plugins，跳过插件安装"
  fi
fi

cat <<EOF

下一步：
  1) 检查配置：        vim $CONFIG
  2) 首次建库（冷模式）：cd $TOOLS_DIR && python3 sync_workshop_maps.py --enable-cold-mode --no-download
  3) 自检：            cd $TOOLS_DIR && python3 web_server.py --selftest
  4) 启动：
       screen -dmS l4d2_helper python3 $TOOLS_DIR/junction_helper.py --follow-srcds
       screen -dmS l4d2_web    python3 $TOOLS_DIR/web_server.py --port 8765
详细步骤见 docs/部署说明.md
EOF
