#!/usr/bin/env bash
# 仅空目录首装。本地默认只绑定回环，公开入口另传 --publish。
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -I scripts/dashboard.py install "$@"
