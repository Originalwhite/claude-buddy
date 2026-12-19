#!/bin/bash
# Install the Claude buddy for the current user.
#   ./install.sh               overlay + hooks (Claude Code runs on this desktop)
#   ./install.sh --no-hooks    overlay only (the desktop, when Claude Code runs elsewhere)
#   ./install.sh --hooks-only  hooks only (the remote box; then set CLAUDE_BUDDY_SSH)
set -euo pipefail
cd "$(dirname "$0")"
REPO="Originalwhite/claude-buddy"
DEST="$HOME/.local/share/claude-buddy"
overlay=1 hooks=1
case "${1:-}" in
    --no-hooks) hooks=0 ;;
    --hooks-only) overlay=0 ;;
    "") ;;
    *) echo "usage: $0 [--no-hooks | --hooks-only]"; exit 1 ;;
esac

mkdir -p "$DEST"
if [ $overlay = 1 ]; then
    python3 -c "import PySide6, numpy" 2>/dev/null || {
        echo "Needs python3 with PySide6 and numpy (e.g. pacman -S pyside6 python-numpy,"
        echo "apt install python3-pyside6.qtwidgets python3-numpy, or pip install PySide6 numpy)."; exit 1; }
    python3 -c "import dbus" 2>/dev/null || echo "note: python dbus (dbus-python) missing: no pointer reactions"
    cp -r buddy "$DEST/"
    if [ -d sprites ]; then
        echo "using local ./sprites"; rm -rf "$DEST/sprites"; cp -r sprites "$DEST/"
    elif [ ! -f "$DEST/sprites/manifest.json" ]; then
        echo "downloading sprites…"
        curl -fL --progress-bar "https://github.com/$REPO/releases/latest/download/sprites.tar.gz" | tar -xz -C "$DEST"
    fi
    mkdir -p "$HOME/.config/systemd/user"
    cp systemd/claude-buddy.service "$HOME/.config/systemd/user/"
    systemctl --user daemon-reload
    systemctl --user enable --now claude-buddy.service
    echo "overlay installed and running (tray icon: Claude buddy)"
fi

if [ $hooks = 1 ]; then
    mkdir -p "$DEST/hooks"
    cp hooks/claude_buddy.py "$DEST/hooks/"
    python3 - "$DEST/hooks/claude_buddy.py" <<'PY'
import json, os, shutil, sys
hook = sys.argv[1]
path = os.path.expanduser("~/.claude/settings.json")
os.makedirs(os.path.dirname(path), exist_ok=True)
cfg = json.load(open(path)) if os.path.exists(path) else {}
if os.path.exists(path):
    shutil.copy(path, path + ".bak-claude-buddy")
cmd = f"python3 {hook}"
entry = {"type": "command", "command": cmd, "timeout": 5, "async": True}
hooks = cfg.setdefault("hooks", {})
for event in ("SessionStart", "UserPromptSubmit", "PreToolUse", "Stop", "Notification", "SessionEnd"):
    groups = hooks.setdefault(event, [])
    if any(h.get("command") == cmd for g in groups for h in g.get("hooks", [])):
        continue
    group = {"hooks": [entry]}
    if event == "PreToolUse":
        group["matcher"] = "*"
    groups.append(group)
json.dump(cfg, open(path, "w"), indent=2)
print("hooks added to", path, "(backup: settings.json.bak-claude-buddy)")
PY
fi
