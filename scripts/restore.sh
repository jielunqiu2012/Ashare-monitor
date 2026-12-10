#!/usr/bin/env bash
# 用法: ./scripts/restore.sh backups/astock-xxx.sql.gz   （会覆盖当前数据库）
source "$(dirname "$0")/common.sh"
load_env
f="${1:?用法: restore.sh <备份文件.sql.gz>}"
[ -f "$f" ] || { echo "文件不存在: $f"; exit 1; }
read -r -p "将覆盖当前数据库 ${POSTGRES_DB:-astock}，输入 yes 继续: " ans
[ "$ans" = "yes" ] || { echo "已取消"; exit 1; }
docker compose stop backend worker frontend
docker compose exec -T postgres psql -U "${POSTGRES_USER:-astock}" -d postgres -c "DROP DATABASE IF EXISTS \"${POSTGRES_DB:-astock}\" WITH (FORCE)" -c "CREATE DATABASE \"${POSTGRES_DB:-astock}\""
gunzip -c "$f" | docker compose exec -T postgres psql -U "${POSTGRES_USER:-astock}" -d "${POSTGRES_DB:-astock}" -v ON_ERROR_STOP=1 >/dev/null
docker compose up -d --wait
echo "恢复完成。"
