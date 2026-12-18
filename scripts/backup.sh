#!/usr/bin/env bash
# 冷备整个数据目录，避免分别复制运行中的 SQLite 和 TSDB。
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ $EUID == 0 && $(pwd -P) == /opt/nezha-deploy ]] || {
    echo "请用 root 执行 cd /opt/nezha-deploy && bash scripts/backup.sh" >&2
    exit 1
}
[[ -s .env && -s data/config.yaml && -s data/sqlite.db ]] || {
    echo '配置或数据库不存在，停止备份。' >&2
    exit 1
}
dest=/var/backups/nezha-deploy
mkdir -p "$dest"
archive=$(mktemp "$dest/$(date -u +%Y%m%dT%H%M%SZ)-XXXXXXXX.tar.gz")
running=$(docker compose ps --services --status running)
# 即使容器正在重启，也必须先停止，不能根据一次 ps 快照推断数据已静止。
docker compose stop dashboard
if [[ $running == dashboard ]]; then
    trap 'docker compose start dashboard' EXIT
fi
tar -czf "$archive" .env data
tar -dzf "$archive"
if [[ $running == dashboard ]]; then
    trap - EXIT
    docker compose start dashboard
fi
sha256sum "$archive" > "$archive.sha256"
printf '已验证冷备份 %s\n' "$archive"
