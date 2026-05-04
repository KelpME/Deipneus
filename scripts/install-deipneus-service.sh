#!/usr/bin/env bash
# install-deipneus-service.sh — Installs systemd service for Deipneus.
# Run with: sudo bash install-deipneus-service.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SERVER="server.py"

if [[ $EUID -ne 0 ]]; then
    echo "Error: run with sudo" >&2
    exit 1
fi

if [[ ! -f "$PROJECT_DIR/$SERVER" ]]; then
    echo "Error: server.py not found at $PROJECT_DIR/$SERVER" >&2
    exit 1
fi

RUN_USER="${SUDO_USER:-$(whoami)}"
if [[ "$RUN_USER" == "root" ]]; then
    echo "Warning: could not detect non-root user. Using current user." >&2
    RUN_USER=$(whoami)
fi

SERVICE_FILE="/etc/systemd/system/deipneus.service"

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=Deipneus Recipe & Inventory Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${PROJECT_DIR}
ExecStart=/usr/bin/python3 ${PROJECT_DIR}/${SERVER}
Restart=on-failure
RestartSec=5
User=${RUN_USER}
Group=${RUN_USER}
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

echo "Service file written to ${SERVICE_FILE}:"
echo "---"
cat "$SERVICE_FILE"
echo "---"

systemctl daemon-reload
systemctl enable deipneus

echo ""
echo "Deipneus service installed."
echo "  Status:  systemctl status deipneus"
echo "  Logs:    journalctl -u deipneus -f"
