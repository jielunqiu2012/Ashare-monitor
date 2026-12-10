#!/usr/bin/env bash
# 备份数据库到 backups/astock-<时间>.sql.gz
source "$(dirname "$0")/common.sh"
load_env
mkdir -p backups
f="backups/astock-$(date +%Y%m%d-%H%M%S).sql.gz"
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-astock}" "${POSTGRES_DB:-astock}" | gzip > "$f"
echo "备份完成: $f ($(du -h "$f" | cut -f1))"
