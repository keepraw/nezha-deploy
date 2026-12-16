#!/usr/bin/env bash
# 仅空目录首装。先通过本机 API 修改上游默认密码，再由管理员单独发布站点。
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -e /etc/caddy/sites/nezha-deploy.caddy || -L /etc/caddy/sites/nezha-deploy.caddy ]]; then
    echo '请先核对现有站点，拒绝在已发布的入口下初始化。' >&2
    exit 1
fi
python3 scripts/dashboard.py init
docker compose config --quiet
docker compose up -d
python3 scripts/dashboard.py password
