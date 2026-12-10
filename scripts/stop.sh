#!/usr/bin/env bash
# 停止服务，保留数据（不会删除 volume）。
source "$(dirname "$0")/common.sh"
docker compose --profile backup --profile redis down
echo "已停止。数据保留在 Docker volume 中。"
