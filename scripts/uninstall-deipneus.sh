#!/usr/bin/env bash
# uninstall-deipneus.sh — Remove Deipneus completely.
#
# Stops & removes systemd services, deletes the personality from Hermes config,
# unlinks skills from Hermes, and removes the project directory.
#
# Usage: sudo bash uninstall-deipneus.sh [--force]
#   --force  Skip confirmation prompts

set -e

PROJECT_DIR="/home/mee/Deipneus"
HERMES_SKILLS="/home/mee/.hermes/skills"

FORCE=false
if [[ "$1" == "--force" ]]; then
    FORCE=true
fi

RUN_USER="${SUDO_USER:-$(logname 2>/dev/null || whoami)}"

DEIPNEUS_SKILLS=(
    Deipneus-baking-science-conversion
    Deipneus-deipneus-ingredient-matching
    Deipneus-deipneus-knowledge-extractor
    Deipneus-deipneus-recipe-extraction
    Deipneus-deipneus-recipe-matching
    Deipneus-deipneus-recipe-standards
    Deipneus-hermes-vision-bridge
    Deipneus-ingredient-normalizer
    Deipneus-inventory-server
    Deipneus-local-web-tool
    Deipneus-vision-bridge-server
)

SYSTEMD_UNITS=(
    deipneus.service
    deipneus-backup.service
    deipneus-backup.timer
)

if [[ "$FORCE" != "true" ]]; then
    echo "This will completely remove Deipneus:"
    echo ""
    echo "  1. Stop & remove systemd services"
    echo "  2. Remove 'deipneus' personality from Hermes config"
    echo "  3. Unlink 11 Deipneus skills from Hermes"
    echo "  4. Delete project directory: $PROJECT_DIR"
    echo ""
    echo -n "Continue? [y/N] "
    read -r ans
    if [[ "$ans" != "y" && "$ans" != "Y" ]]; then
        echo "Aborted."
        exit 0
    fi
    echo ""
fi

echo "=== Step 1: Stopping and removing systemd services ==="
for unit in "${SYSTEMD_UNITS[@]}"; do
    if systemctl is-active "$unit" &>/dev/null; then
        echo "  Stopping $unit..."
        systemctl stop "$unit" 2>/dev/null || true
    fi
    if systemctl is-enabled "$unit" &>/dev/null; then
        echo "  Disabling $unit..."
        systemctl disable "$unit" 2>/dev/null || true
    fi
    if [[ -f "/etc/systemd/system/$unit" ]]; then
        echo "  Removing /etc/systemd/system/$unit"
        rm "/etc/systemd/system/$unit"
    fi
done
systemctl daemon-reload
echo "  Done."
echo ""

echo "=== Step 2: Removing Deipneus personality from Hermes ==="
su - "$RUN_USER" -c "python3 $PROJECT_DIR/scripts/remove-personality.py" 2>&1 || echo "  Warning: personality removal failed."
echo ""

echo "=== Step 3: Unlinking Deipneus skills from Hermes ==="
for skill in "${DEIPNEUS_SKILLS[@]}"; do
    target="${HERMES_SKILLS}/${skill}"
    if [[ -L "$target" ]]; then
        echo "  Unlinking $skill"
        rm "$target"
    else
        echo "  [SKIP] $skill — not linked"
    fi
done
echo ""

echo "=== Step 4: Deleting project directory ==="
if [[ -d "$PROJECT_DIR" ]]; then
    echo "  Removing $PROJECT_DIR ..."
    rm -rf "$PROJECT_DIR"
    echo "  Deleted."
else
    echo "  Not found — nothing to delete."
fi
echo ""

echo "Deipneus has been fully uninstalled."
echo ""
echo "Remaining (delete manually if desired):"
echo "  ~/.ssh/deipneus       — GitHub deploy SSH key"
echo "  ~/.ssh/deipneus.pub   — GitHub deploy public key"
