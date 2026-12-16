#!/usr/bin/env bash
# 仅空目录首装。先通过本机 API 修改上游默认密码，再由管理员单独发布站点。
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -e /etc/caddy/sites/nezha-deploy.caddy || -L /etc/caddy/sites/nezha-deploy.caddy ]]; then
    echo '请先核对现有站点，拒绝在已发布的入口下初始化。' >&2
    exit 1
fi
if [[ -n ${DOCKER_HOST:-} || -n ${DOCKER_CONTEXT:-} || -n ${COMPOSE_FILE:-} || -n ${COMPOSE_PROJECT_NAME:-} ]]; then
    echo '请取消远程 Docker 和 Compose 覆盖变量后再安装。' >&2
    exit 1
fi
if [[ $(docker context inspect --format '{{.Endpoints.docker.Host}}') != unix:///var/run/docker.sock ]]; then
    echo '请使用宿主机默认 Docker 套接字。' >&2
    exit 1
fi
existing=$(docker ps -aq --filter label=com.docker.compose.project=nezha-deploy)
if [[ -n $existing ]]; then
    echo '已存在同名 Compose 容器，拒绝首装。' >&2
    exit 1
fi
python3 scripts/dashboard.py init
docker compose config --quiet
docker compose up -d
python3 scripts/dashboard.py password
