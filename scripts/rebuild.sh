#!/usr/bin/env bash
# 重建镜像并重启（数据保留）。
source "$(dirname "$0")/common.sh"
ensure_env
load_env
docker compose build --no-cache
docker compose up -d --wait --wait-timeout 300
docker compose ps
