#!/usr/bin/env bash
# 从 backup_db.sh 生成的 .sql 或 .sql.gz 恢复数据库。
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "用法: $0 <backup.sql|backup.sql.gz>" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."
FILE="$1"
if [ ! -f "$FILE" ]; then
    echo "备份文件不存在: $FILE" >&2
    exit 1
fi

echo "将使用 $FILE 恢复数据库，请确认当前没有正在进行的考试。"
read -r -p "输入 RESTORE 继续: " CONFIRM
if [ "$CONFIRM" != "RESTORE" ]; then
    echo "已取消"
    exit 1
fi

if [[ "$FILE" == *.gz ]]; then
    gzip -dc "$FILE"
else
    cat "$FILE"
fi | docker compose exec -T mysql sh -c \
    'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql -uroot'
echo "恢复完成"
