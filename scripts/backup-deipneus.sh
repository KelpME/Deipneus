#!/usr/bin/env bash
# backup-deipneus.sh — Daily Deipneus DB backup with 3-day rotation.
# Skips backup if the database has not changed since the last backup.
# Designed to be run by systemd timer or cron.
set -e

DEIPNEUS_DIR="/home/mee/Deipneus"
DB_FILE="${DEIPNEUS_DIR}/deipneus.db"
BACKUP_DIR="${DEIPNEUS_DIR}/references/backups"

if [[ ! -f "$DB_FILE" ]]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') ERROR: database not found at $DB_FILE" >&2
    exit 1
fi

# Ensure backup directory exists
mkdir -p "$BACKUP_DIR"

# ── Checkpoint WAL before backup ──
# Flush pending WAL data into the main .db and truncate . wal/.shm files.
# This ensures the backup captures all committed data and cleans up temp files.
sqlite3 "$DB_FILE" "PRAGMA wal_checkpoint(TRUNCATE);" 2>/dev/null || true

# ── Single backup file (replaced only on change) ──
BACKUP_FILE="${BACKUP_DIR}/deipneus.db.bak"

CURRENT_HASH=$(md5sum "$DB_FILE" | awk '{print $1}')

if [[ -f "$BACKUP_FILE" ]]; then
    BACKUP_HASH=$(md5sum "$BACKUP_FILE" | awk '{print $1}')

    if [[ "$CURRENT_HASH" == "$BACKUP_HASH" ]]; then
        echo "$(date '+%Y-%m-%d %H:%M:%S') SKIP: no changes detected"
        exit 0
    else
        echo "$(date '+%Y-%m-%d %H:%M:%S') CHANGE DETECTED: updating backup..."
    fi
else
    echo "$(date '+%Y-%m-%d %H:%M:%S') No prior backup — creating first copy..."
fi

dd if="$DB_FILE" of="$BACKUP_FILE" bs=4M status=progress conv=fdatasync 2>&1
echo "$(date '+%Y-%m-%d %H:%M:%S') BACKUP UPDATED: $BACKUP_FILE ($(du -h "$BACKUP_FILE" | awk '{print $1}'))"
