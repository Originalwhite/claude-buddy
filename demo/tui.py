#!/usr/bin/env python3
"""Simulated Claude Code session for the buddy demo video.

Draws a Claude Code-style terminal session and appends the matching buddy
events to ~/.cache/claude-buddy/events.jsonl on the same clock, so bubbles
and animations line up with what's on screen.
"""
import json
import os
import random
import sys
import time

EVENTS = os.path.expanduser("~/.cache/claude-buddy/events.jsonl")
OR, GR, RD, DIM, B, R = "\033[38;5;173m", "\033[38;5;114m", "\033[38;5;174m", "\033[2m", "\033[1m", "\033[0m"
T0 = time.monotonic()


def at(sec):
    """Wait until `sec` seconds into the demo."""
    d = T0 + sec - time.monotonic()
    if d > 0:
        time.sleep(d)


def out(s="", end="\n"):
    sys.stdout.write(s + end)
    sys.stdout.flush()


def event(kind, **kw):
    with open(EVENTS, "a") as f:
        f.write(json.dumps({"event": kind, "ts": time.time(), "session": "demo", **kw}) + "\n")


def typed(s, cps=16, jitter=0.5):
    for ch in s:
        out(ch, end="")
        time.sleep(random.uniform(1 - jitter, 1 + jitter) / cps)


def spinner(label, secs):
    frames = "·✢✳✶✻✽✻✶✳✢"
    t = time.monotonic()
    i = 0
    while time.monotonic() - t < secs:
        out(f"\r{OR}{frames[i % len(frames)]} {label}…{R} {DIM}(esc to interrupt){R}   ", end="")
        time.sleep(0.12)
        i += 1
    out("\r\033[2K", end="")


def tool(name, arg, result, ok=True):
    out(f"{GR if ok else OR}⏺{R} {B}{name}{R}({arg})")
    out(f"  {DIM}⎿  {result}{R}")
    out()


def say(text):
    out(f"⏺ {text}")
    out()


def prompt_box(text=""):
    width = 96
    out(f"{DIM}╭{'─' * width}╮{R}")
    out(f"{DIM}│{R} > {text}{' ' * (width - 3 - len(text))}{DIM}│{R}")
    out(f"{DIM}╰{'─' * width}╯{R}")


def main():
    random.seed(4)
    out("\033]0;Claude buddy demo\007\033[2J\033[H\033[?25l", end="")
    at(1.5)
    out(f"{GR}~/projects/acme-web{R} $ ", end="")
    time.sleep(0.6)
    typed("claude", cps=9)
    out()
    at(4.0)
    out(f"{OR}╭{'─' * 50}╮{R}")
    out(f"{OR}│{R} {OR}✻{R} Welcome to {B}Claude Code{R}!{' ' * 28}{OR}│{R}")
    out(f"{OR}│{R}{' ' * 50}{OR}│{R}")
    out(f"{OR}│{R}   {DIM}cwd: ~/projects/acme-web{R}{' ' * 23}{OR}│{R}")
    out(f"{OR}╰{'─' * 50}╯{R}")
    out()
    event("session_start")                       # buddy walks in and waves

    at(12.0)
    out("\033[?25h", end="")
    out(f"{B}>{R} ", end="")
    request = "add a dark mode toggle to the settings page"
    typed(request, cps=15)
    at(16.5)
    out("\033[?25l")
    out()
    event("prompt", text=request)                 # thinking + bubble with the prompt
    spinner("Pondering", 2.5)

    at(19.5)
    say("I'll start by looking at how the settings page and theme are set up.")
    event("tool", tool="Read", text="Reading SettingsPage.tsx")
    spinner("Reading", 1.6)
    tool("Read", "src/settings/SettingsPage.tsx", "Read 182 lines")
    at(23.5)
    event("tool", tool="Grep", text="Looking for useTheme")
    spinner("Searching", 1.4)
    tool("Search", 'pattern: "useTheme", path: "src"', "Found 6 files")

    at(28.0)
    event("tool", tool="Edit", text="Editing SettingsPage.tsx")
    spinner("Editing", 2.0)
    out(f"{GR}⏺{R} {B}Update{R}(src/settings/SettingsPage.tsx)")
    out(f"  {DIM}⎿  Updated src/settings/SettingsPage.tsx with 14 additions and 2 removals{R}")
    for ln, kind, code in ((41, " ", "  <Section title=\"Appearance\">"),
                           (42, "-", "    <FontSizePicker />"),
                           (42, "+", "    <FontSizePicker />"),
                           (43, "+", "    <Toggle label=\"Dark mode\" checked={theme === 'dark'}"),
                           (44, "+", "            onChange={(on) => setTheme(on ? 'dark' : 'light')} />")):
        col = GR if kind == "+" else RD if kind == "-" else DIM
        out(f"       {DIM}{ln:>3}{R} {col}{kind} {code}{R}")
        time.sleep(0.15)
    out()
    at(33.5)
    event("tool", tool="Write", text="Writing dark.css")
    spinner("Writing", 1.5)
    tool("Write", "src/theme/dark.css", "Wrote 38 lines to src/theme/dark.css")

    at(38.0)
    out(f"{OR}╭{'─' * 70}╮{R}")
    out(f"{OR}│{R} {B}Bash command{R}{' ' * 57}{OR}│{R}")
    out(f"{OR}│{R}   npm test -- settings{' ' * 48}{OR}│{R}")
    out(f"{OR}│{R}   {DIM}Run the test suite{R}{' ' * 49}{OR}│{R}")
    out(f"{OR}│{R} Do you want to proceed?{' ' * 46}{OR}│{R}")
    out(f"{OR}│{R} {OR}❯ 1. Yes{R}{' ' * 61}{OR}│{R}")
    out(f"{OR}│{R}   2. No{' ' * 62}{OR}│{R}")
    out(f"{OR}╰{'─' * 70}╯{R}")
    event("notify", text="Claude needs your permission to use Bash")   # talking + bubble
    at(43.5)
    out("\033[8A\033[J", end="")                  # the dialog goes away once answered
    event("tool", tool="Bash", text="Run the test suite")              # hammering
    out(f"{GR}⏺{R} {B}Bash{R}(npm test -- settings)")
    for line in ("PASS  src/settings/SettingsPage.test.tsx",
                 "PASS  src/theme/theme.test.ts",
                 "PASS  src/settings/Toggle.test.tsx",
                 "Tests: 24 passed, 24 total"):
        time.sleep(1.1)
        out(f"  {DIM}⎿{R}  {GR if line.startswith('PASS') else ''}{line}{R}")
    out()

    at(50.5)
    event("tool", tool="WebSearch", text="Searching: prefers-color-scheme support")  # looking around
    spinner("Searching the web", 3.0)
    tool("Web Search", '"prefers-color-scheme" browser support', "Did 1 search in 3s")

    at(56.0)
    reply = ("Dark mode is in: a toggle under Appearance, saved per user, "
             "and it follows the system theme until you pick one.")
    say(reply)
    event("stop", text=reply)                     # jump + reply bubble
    prompt_box()

    # idle: the buddy's pastimes
    at(65.0)
    event("goto", x=int(os.environ.get("SCREEN", "3840x2160").split("x")[0]) - 890)
    at(72.0)
    event("hobby", name="dance", duration=8, text="Dance break!")
    at(82.5)
    event("hobby", name="moon", duration=10, text="Pretty moon tonight…")
    at(96.0)
    event("hobby", name="grass", duration=8.5, text="Touching grass.")
    at(108.0)
    event("hobby", name="nap", duration=14)
    at(113.0)
    os.system("notify-send -a 'Build' -t 5000 'Deploy finished' 'acme-web is live on staging' >/dev/null 2>&1")

    at(123.0)
    out("\033[2A\r\033[4C\033[?25h", end="")   # into the prompt box
    typed("/exit", cps=8)
    out("\033[?25l\n\n")
    event("session_end")                          # gets up, waves goodbye, walks off
    at(133.0)
    open("/tmp/buddy-demo.done", "w").close()


if __name__ == "__main__":
    try:
        main()
    finally:
        out("\033[?25h", end="")
