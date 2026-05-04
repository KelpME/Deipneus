#!/usr/bin/env bash
# backup-sqlite.sh — Daily SQLite DB backup with N-day rotation.
# Skips backup if the database has not changed since the last backup (MD5 hash compare).
# Designed to be run by systemd timer or cron.
#
# Usage: sudo bash backup-sqlite.sh /path/to/database.db /path/to/backup-dir 3
#   arg1: path to the SQLite database file
#   arg2: backup output directory
#   arg3: retention days (delete backups older than this)
set -e

DB_FILE="${1:?Usage: backup-sqlite.sh <db-file> <backup-dir> <retention-days>}"
BACKUP_DIR="${2:?Missing backup-dir}"
RETENTION_DAYS="${3:-3}"

if [[ ! -f "$DB_FILE" ]]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') ERROR: database not found at $DB_FILE" >&2
    exit 1
fi

mkdir -p "$BACKUP_DIR"

# Find the most recent backup in the target dir (any .db or .sqlite file)
LATEST_BACKUP=$(find "$BACKUP_DIR" -maxdepth 1 \( -name '*.db' -o -name '*.sqlite' -o -name '*.db.*' \) -type f -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | awk '{print $2}')

if [[ -n "$LATEST_BACKUP" ]]; then
    CURRENT_HASH=$(md5sum "$DB_FILE" | awk '{print $1}')
    BACKUP_HASH=$(md5sum "$LATEST_BACKUP" | awk '{print $1}')

    if [[ "$CURRENT_HASH" == "$BACKUP_HASH" ]]; then
        echo "$(date '+%Y-%m-%d %H:%M:%S') SKIP: no changes detected (hash matches $(basename "$LATEST_BACKUP"))"
        exit 0
    else
        echo "$(date '+%Y-%m-%d %H:%M:%S') CHANGE DETECTED: backing up..."
    fi
else
    echo "$(date '+%Y-%m-%d %H:%M:%S') No prior backups — creating first backup..."
fi

TIMESTAMP=$(date '+%Y%m%d_%H%M%S')
BASENAME=$(basename "$DB_FILE" | sed 's/\.[^.]*$//')  # strip extension
EXTENSION="${DB_FILE##*.}"
BACKUP_FILE="${BACKUP_DIR}/${BASENAME}-${TIMESTAMP}.${EXTENSION}"

# Safe atomic copy with fsync
dd if="$DB_FILE" of="$BACKUP_FILE" bs=4M status=progress conv=fdatasync 2>&1
echo "$(date '+%Y-%m-%d %H:%M:%S') BACKUP CREATED: $(basename "$BACKUP_FILE") ($(du -h "$BACKUP_FILE" | awk '{print $1}'))"

# Rotate: delete backups older than RETENTION_DAYS
DELETED=$(find "$BACKUP_DIR" -maxdepth 1 \( -name "${BASENAME}-*.${EXTENSION}" -o -name "${BASENAME}.db" -o -name "${BASENAME}.sqlite" \) -type f -mtime +${RETENTION_DAYS} -print -delete 2>/dev/null | wc -l)
if [[ "$DELETED" -gt 0 ]]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') ROTATED: deleted $DELETED old backup(s) (>${RETENTION_DAYS} days)"
fi

echo "$(date '+%Y-%m-%d %H:%M:%S') Done. Backup count: $(find "$BACKUP_DIR" -maxdepth 1 -name "${BASENAME}-*.${EXTENSION}" -type f | wc -l)"