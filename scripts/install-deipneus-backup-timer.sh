#!/usr/bin/env bash
# install-deipneus-backup-timer.sh
# Installs a systemd timer + service to back up the Deipneus DB daily.
# Run with: sudo bash install-deipneus-backup-timer.sh
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKUP_SCRIPT="${SCRIPT_DIR}/backup-deipneus.sh"
SERVICE_NAME="deipneus-backup"

if [[ $EUID -ne 0 ]]; then
    echo "Error: run with sudo" >&2
    exit 1
fi

if [[ ! -f "$BACKUP_SCRIPT" ]]; then
    echo "Error: backup-deipneus.sh not found at $BACKUP_SCRIPT" >&2
    exit 1
fi

# ── Timer unit ──────────────────────────────────────────────────────────────
cat > "/etc/systemd/system/${SERVICE_NAME}.timer" <<EOF
[Unit]
Description=Daily Deipneus Database Backup Timer

[Timer]
OnCalendar=daily
Persistent=true
# Randomize delay up to 1 hour to avoid startup spikes
RandomizedDelaySec=3600

[Install]
WantedBy=timers.target
EOF

# ── Service unit ────────────────────────────────────────────────────────────
cat > "/etc/systemd/system/${SERVICE_NAME}.service" <<EOF
[Unit]
Description=Deipneus Database Backup

[Service]
Type=oneshot
ExecStart=$BACKUP_SCRIPT
# Run as root so it can read the DB regardless of permissions
EOF

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}.timer"

echo ""
echo "Backup timer installed and enabled."
echo "  Timer:     systemctl list-timers --all | grep deipneus"
echo "  Run now:   sudo systemctl start ${SERVICE_NAME}.service"
echo "  Logs:      journalctl -u ${SERVICE_NAME} -f"
echo "  Disable:   systemctl disable --now ${SERVICE_NAME}.timer"
