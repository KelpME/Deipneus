#!/usr/bin/env bash
# install-systemd-service.sh
# Usage: chmod +x install-systemd-service.sh
#        sudo ./install-systemd-service.sh [SERVICE_NAME] [WORK_DIR] [PYTHON_PATH]
#
# Defaults: name=read from dir name, dir=script's parent dir, python=/usr/bin/python3
# Runs as current user. For system-level install, use sudo.
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
WORK_DIR="${2:-$SCRIPT_DIR}"
PYTHON="${3:-/usr/bin/python3}"

# Derive service name from directory if not provided
if [ -z "$1" ]; then
    SERVICE_NAME="$(basename "$WORK_DIR" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/-/g')"
else
    SERVICE_NAME="$1"
fi

# Find the server file (common names)
SERVER=""
for candidate in "$WORK_DIR/server.py" "$WORK_DIR/main.py" "$WORK_DIR/app.py"; do
    if [ -f "$candidate" ]; then
        SERVER="$candidate"; break
    fi
done

if [ -z "$SERVER" ]; then
    echo "Error: no server.py/main.py/app.py found in $WORK_DIR" >&2
    exit 1
fi

SYSTEMD_DIR="/etc/systemd/system"
SERVICE_FILE="${SYSTEMD_DIR}/${SERVICE_NAME}.service"

# Detect if we have root
if [[ $EUID -ne 0 ]]; then
    echo "Warning: not running as root. Writing to user systemd dir (~/.config/systemd/user/)."
    SYSTEMD_DIR="$HOME/.config/systemd/user"
    mkdir -p "$SYSTEMD_DIR"
    SERVICE_FILE="${SYSTEMD_DIR}/${SERVICE_NAME}.service"
    INSTALL_TARGET="--user"
    WANTS=""
    AFTER="network.target"
    WANTEDBY="default.target"
    USER_GROUP=""
else
    INSTALL_TARGET=""
    WANTS="Wants=network-online.target"
    AFTER="network-online.target tailscaled.service"
    WANTEDBY="multi-user.target"
    USER_GROUP="User=$(whoami)\nGroup=$(id -gn)"
fi

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=${SERVICE_NAME^} Server
After=${AFTER}
${WANTS}

[Service]
Type=simple
WorkingDirectory=${WORK_DIR}
ExecStart=${PYTHON} ${SERVER}
Restart=on-failure
RestartSec=5
$(echo -e "$USER_GROUP")
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=${WANTEDBY}
EOF

echo "Service file: ${SERVICE_FILE}"
echo "---"
cat "$SERVICE_FILE"
echo "---"

systemctl ${INSTALL_TARGET} daemon-reload
systemctl ${INSTALL_TARGET} enable "${SERVICE_NAME}"
systemctl ${INSTALL_TARGET} start "${SERVICE_NAME}"

echo ""
echo "Installed and started \`${SERVICE_NAME}\`"
echo "  Status:  systemctl ${INSTALL_TARGET} status ${SERVICE_NAME}"
echo "  Logs:    journalctl ${INSTALL_TARGET} -u ${SERVICE_NAME} -f"
echo "  Stop:    systemctl ${INSTALL_TARGET} stop ${SERVICE_NAME}"
echo "  Remove:  systemctl ${INSTALL_TARGET} stop ${SERVICE_NAME} && systemctl ${INSTALL_TARGET} disable ${SERVICE_NAME} && rm ${SERVICE_FILE}"
