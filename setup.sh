#!/bin/sh
# Symlinks keep installations up to date with this checkout.
set -eu
root=$(CDPATH='' cd "$(dirname "$0")" && pwd -P)
skill="$root/skills/claude-monitor"
skill_link="$HOME/.agents/skills/claude-monitor"
cli="$skill/scripts/monitor.py"
cli_link="$HOME/.local/bin/ccmonitor"

linked() {
    [ -L "$1" ] && [ "$(readlink "$1")" = "$2" ]
}
preflight() {
    if ! linked "$1" "$2" && { [ -e "$1" ] || [ -L "$1" ]; }; then
        echo "Refusing to overwrite $1" >&2
        exit 1
    fi
}
link_once() {
    if ! linked "$1" "$2"; then ln -s "$2" "$1"; fi
}
unlink_ours() {
    if linked "$1" "$2"; then unlink "$1"; fi
}

case "${1:-check}" in
    check)
        missing=0
        for tool in git python3 claude codex; do
            if command -v "$tool" >/dev/null; then
                printf '%s  %s\n' "$tool" "$(command -v "$tool")"
            else
                echo "Missing $tool"
                missing=1
            fi
        done
        if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
            echo 'Python 3.9 or newer is required.'
            missing=1
        fi
        if command -v atuin >/dev/null; then
            echo 'Atuin found. Check /mcp in Codex for the connection.'
        else
            echo 'Atuin unavailable. Live reading still works.'
        fi
        if linked "$skill_link" "$skill" && linked "$cli_link" "$cli"; then
            echo 'Both links point to this checkout.'
        else
            echo 'This checkout is not fully linked.'
        fi
        exit "$missing"
        ;;
    install)
        test -f "$skill/SKILL.md" && test -x "$cli" || exit 1
        preflight "$skill_link" "$skill"
        preflight "$cli_link" "$cli"
        mkdir -p "$(dirname "$skill_link")" "$(dirname "$cli_link")"
        link_once "$skill_link" "$skill"
        link_once "$cli_link" "$cli"
        echo "Start a new Codex chat and try \$claude-monitor."
        case ":$PATH:" in
            *":$HOME/.local/bin:"*) ;;
            *) echo 'Use ~/.local/bin/ccmonitor or add ~/.local/bin to PATH.' ;;
        esac
        ;;
    uninstall)
        unlink_ours "$skill_link" "$skill"
        unlink_ours "$cli_link" "$cli"
        echo 'Removed links owned by this checkout.'
        ;;
    *)
        echo 'Usage: ./setup.sh [check|install|uninstall]' >&2
        exit 2
        ;;
esac
