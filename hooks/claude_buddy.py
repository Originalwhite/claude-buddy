#!/usr/bin/env python3
"""Claude Code hook -> Claude buddy.

Turns hook events into one-line JSON events appended to
~/.cache/claude-buddy/events.jsonl, where the buddy overlay picks them up.
On session start and on each prompt it also starts the buddy's systemd user
service if it isn't running.

Claude Code on the same machine as your desktop: nothing to configure.

Claude Code on a remote box (the desktop reachable over SSH, e.g. through a
reverse tunnel): set CLAUDE_BUDDY_SSH to the ssh arguments for reaching the
desktop, e.g.
    export CLAUDE_BUDDY_SSH="-p 2222 -i ~/.ssh/desktop_key me@localhost"
The push runs detached and fails silently when the desktop is off.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import time

EVENTS = "~/.cache/claude-buddy/events.jsonl"
APPEND = f"mkdir -p ~/.cache/claude-buddy && cat >> {EVENTS}"
# a no-op if it's running; tool events don't do this, so quitting the buddy from
# its tray menu sticks until your next prompt
ENSURE = ("command -v systemctl >/dev/null && { systemctl --user is-active -q claude-buddy.service"
          " || systemctl --user start claude-buddy.service; } >/dev/null 2>&1")


def clean(text, limit=150):
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"[`*_#>|]", "", text)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "…"


def tool_text(name, inp):
    base = lambda p: os.path.basename(str(p or "")) or "a file"
    if name == "Bash":
        return clean(inp.get("description") or inp.get("command", ""), 60)
    if name in ("Edit", "MultiEdit", "NotebookEdit"):
        return f"Editing {base(inp.get('file_path') or inp.get('notebook_path'))}"
    if name == "Write":
        return f"Writing {base(inp.get('file_path'))}"
    if name == "Read":
        return f"Reading {base(inp.get('file_path'))}"
    if name in ("Grep", "Glob"):
        return f"Looking for {clean(inp.get('pattern', ''), 40)}"
    if name == "WebSearch":
        return f"Searching: {clean(inp.get('query', ''), 50)}"
    if name == "WebFetch":
        return "Reading a web page"
    if name in ("Agent", "Task"):
        return f"Delegating: {clean(inp.get('description', ''), 50)}"
    return ""  # quiet for everything else; the work animation is enough


def last_assistant_text(transcript_path):
    """Last assistant text block from the session transcript (JSONL)."""
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 400_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("type") != "assistant":
            continue
        content = entry.get("message", {}).get("content", [])
        texts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
        if any(t.strip() for t in texts):
            return " ".join(texts)
    return ""


def to_event(data):
    hook = data.get("hook_event_name", "")
    if hook == "SessionStart":
        return {"event": "session_start"}
    if hook == "UserPromptSubmit":
        return {"event": "prompt"}
    if hook == "PreToolUse":
        name = data.get("tool_name", "")
        return {"event": "tool", "tool": name, "text": tool_text(name, data.get("tool_input") or {})}
    if hook == "Stop":
        text = data.get("last_assistant_message") or last_assistant_text(data.get("transcript_path", ""))
        return {"event": "stop", "text": clean(text)}
    if hook == "Notification":
        return {"event": "notify", "text": clean(data.get("message", ""), 120)}
    if hook == "SessionEnd":
        return {"event": "session_end"}
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    ev = to_event(data)
    if not ev:
        return
    ev["ts"] = time.time()
    ev["session"] = data.get("session_id", "")[:8]
    line = (json.dumps(ev) + "\n").encode()
    ensure = ev["event"] in ("session_start", "prompt")
    remote = os.environ.get("CLAUDE_BUDDY_SSH")
    if remote:
        sock = os.path.expanduser("~/.ssh/cm-claude-buddy-%r@%h:%p")
        cmd = (["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
                # reuse one connection for bursts of tool calls
                "-o", "ControlMaster=auto", "-o", f"ControlPath={sock}", "-o", "ControlPersist=600"]
               + shlex.split(remote) + [APPEND + ("; " + ENSURE if ensure else "")])
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            proc.stdin.write(line)
            proc.stdin.close()
        except BrokenPipeError:
            pass
        return  # don't wait: ssh finishes on its own in the background
    path = os.path.expanduser(EVENTS)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "ab") as f:
        f.write(line)
    if ensure:
        subprocess.Popen(["sh", "-c", ENSURE], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
