#!/usr/bin/env bash
# install-deipneus-skills.sh — Symlink Deipneus skills into Hermes.
#
# Usage: bash install-deipneus-skills.sh [install|remove|update]
#
# install — Create symlinks for all skills in skills/ -> ~/.hermes/skills/
# remove  — Delete symlinks for Deipneus skills from ~/.hermes/skills/
# update  — Refresh symlinks (remove then install)
#
# Defaults to 'install' if no argument given.

set -e

DEIPNEUS_DIR="/home/mee/Deipneus"
SKILLS_SOURCE="${DEIPNEUS_DIR}/skills"
HERMES_SKILLS="${HOME}/.hermes/skills"
ACTION="${1:-install}"

if [[ ! -d "$SKILLS_SOURCE" ]]; then
    echo "Error: Skills source not found at $SKILLS_SOURCE"
    exit 1
fi

count=0

install() {
    for skill_dir in "$SKILLS_SOURCE"/*/; do
        [[ -d "$skill_dir" ]] || continue
        skill_name=$(basename "$skill_dir")
        target="${HERMES_SKILLS}/${skill_name}"
        source_abs=$(realpath "$skill_dir")

        if [[ -L "$target" ]]; then
            existing=$(readlink "$target")
            if [[ "$existing" == "$source_abs" ]]; then
                echo "  [OK]   $skill_name (already linked)"
                ((count++)) || true
                continue
            else
                echo "  [UPD]  $skill_name (repointing from $existing)"
                rm "$target"
            fi
        elif [[ -e "$target" ]]; then
            echo "  [SKIP] $skill_name — already exists as a real directory/file (not a symlink)"
            ((count++)) || true
            continue
        else
            echo "  [LINK] $skill_name -> $source_abs"
        fi

        ln -s "$source_abs" "$target"
        ((count++)) || true
    done
    echo "Done. $count skills processed."
}

remove() {
    for skill_dir in "$SKILLS_SOURCE"/*/; do
        [[ -d "$skill_dir" ]] || continue
        skill_name=$(basename "$skill_dir")
        target="${HERMES_SKILLS}/${skill_name}"

        if [[ -L "$target" ]]; then
            echo "  [RM]   $skill_name"
            rm "$target"
            ((count++)) || true
        elif [[ -e "$target" ]]; then
            echo "  [SKIP] $skill_name — not a symlink, skipping"
        else
            echo "  [NONE] $skill_name — not linked"
        fi
    done
    echo "Done. $count skills unlinked."
}

case "$ACTION" in
    install) install ;;
    remove)  remove ;;
    update)  remove && echo "" && install ;;
    *)
        echo "Usage: $0 [install|remove|update]"
        exit 1
        ;;
esac
