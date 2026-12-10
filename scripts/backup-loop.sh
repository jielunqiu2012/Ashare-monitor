#!/bin/sh
# 在 backup 容器内循环执行：每 BACKUP_INTERVAL_HOURS 小时备份一次，保留最近 BACKUP_KEEP 份。
while true; do
  f="/backups/astock-$(date +%Y%m%d-%H%M%S).sql.gz"
  if pg_dump | gzip > "$f"; then echo "backup ok: $f"; else echo "backup FAILED"; rm -f "$f"; fi
  ls -1t /backups/astock-*.sql.gz 2>/dev/null | tail -n +$((BACKUP_KEEP + 1)) | xargs -r rm -f
  sleep $((BACKUP_INTERVAL_HOURS * 3600))
done
