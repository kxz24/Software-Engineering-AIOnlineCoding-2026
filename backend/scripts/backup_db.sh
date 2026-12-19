#!/usr/bin/env bash
# 备份 MySQL 数据库；默认使用 docker-compose.yml，也可通过 COMPOSE_FILE 指定部署文件。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."

BACKUP_DIR="${BACKUP_DIR:-backups}"
KEEP="${BACKUP_KEEP:-30}"
mkdir -p "$BACKUP_DIR"

STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$BACKUP_DIR/aicoding-$STAMP.sql.gz"

docker compose exec -T mysql sh -c \
  'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysqldump -uroot --single-transaction --routines --triggers --databases "$MYSQL_DATABASE"' \
  | gzip > "$OUT"

chmod 600 "$OUT"
ls -1t "$BACKUP_DIR"/aicoding-*.sql.gz 2>/dev/null | tail -n +$((KEEP + 1)) | xargs -r rm -f
echo "备份完成: $OUT"
