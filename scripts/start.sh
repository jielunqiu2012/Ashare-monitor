#!/usr/bin/env bash
# 一键启动全部核心服务。可选：./scripts/start.sh --profile backup
source "$(dirname "$0")/common.sh"
ensure_env
load_env
docker compose "$@" up -d --build --wait --wait-timeout 300
docker compose ps
echo
echo "前端地址: http://localhost:${FRONTEND_PORT:-3000}"
echo "首次使用请点击页面顶部「刷新全部数据」。"
