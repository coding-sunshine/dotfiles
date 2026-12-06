#!/usr/bin/env python3
"""PreToolUse budget brake: refuse NEW fan-out once today's spend passes a ceiling.

Fan-out means a subagent (Task/Agent tool) or an agent launched from Bash
(orca worker / worktree agent / agent launch with --agent claude, headless claude).
Work already running is never touched, and the main thread keeps working.

Spend is estimated from local Claude Code transcripts in API-equivalent USD.
A subscription is not billed in dollars; the figure is a consistent yardstick.
On 2026-12-02 and 12-03 (half a weekly limit in two days) it read $615 and $551.

Owner controls, set in the shell that starts the session:
  CLAUDE_BUDGET_USD=500   change today's ceiling (default 300)
  CLAUDE_BUDGET_OFF=1     switch the brake off
Over the ceiling the hook answers "ask": the owner approves or refuses each
launch. A same-day approval for more goes in ~/.claude/budget-override.json,
written only after the owner says yes in conversation.

Prints a deny decision on stdout when over the ceiling, nothing otherwise.
Any error fails open: a broken brake must never block work.
"""

import datetime
import glob
import json
import os
import re
import sys
import time

STATE = os.path.expanduser("~/.claude/budget-state.json")
# Written by an agent only after the owner approves more spend in conversation:
#   {"day": "YYYY-MM-DD", "usd": 600}
OVERRIDE = os.path.expanduser("~/.claude/budget-override.json")


def ceiling():
    limit = float(os.environ.get("CLAUDE_BUDGET_USD") or 300)
    try:
        with open(OVERRIDE) as handle:
            approved = json.load(handle)
        if approved.get("day") == datetime.date.today().isoformat():
            limit = max(limit, float(approved["usd"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return limit


CEILING = ceiling()
CACHE_SECONDS = 120
BASE = {
    "fable": 8.0,
    "mythos": 8.0,
    "opus": 4.0,
    "sonnet": 2.0,
    "haiku": 0.5,
}  # USD per MTok input
CACHE_READ = {"fable": 0.025, "mythos": 0.025}  # others 0.05
LAUNCH = re.compile(
    # Claude launches only: other agents (Antigravity, Grok) draw on their own quota.
    r"\borca\b[^;&|]*\b(worker-start|agent\s+launch|worktree\s+create)\b[^;&|]*--agent[\s=]+claude\b"
    # Headless claude as the command itself, not a path such as ~/.claude.
    r"|(?:^|[;&|(]\s*)claude\s+(?:[^;&|]*\s)?(?:-p|--print)\b",
    re.DOTALL,
)
# Diff reviewers stay allowed over the ceiling: skipping review would trade quality for cost.
REVIEWERS = {
    "code-reviewer",
    "auditor",
    "feature-dev:code-reviewer",
    "caveman:cavecrew-reviewer",
}


def family(model):
    for name in BASE:
        if name in model:
            return name
    return "sonnet"


def spend_today():
    start = (
        datetime.datetime.now()
        .astimezone()
        .replace(hour=0, minute=0, second=0, microsecond=0)
    )
    best = {}
    for path in glob.glob(
        os.path.expanduser("~/.claude/projects") + "/**/*.jsonl", recursive=True
    ):
        try:
            if os.path.getmtime(path) < start.timestamp():
                continue
            with open(path, errors="ignore") as handle:
                for line in handle:
                    if '"usage"' not in line:
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    msg = row.get("message") or {}
                    use = msg.get("usage")
                    stamp = row.get("timestamp")
                    if not use or not stamp:
                        continue
                    if (
                        datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                        < start
                    ):
                        continue
                    # A message is logged several times while it streams; keep the fullest copy.
                    key = (msg.get("id"), row.get("requestId"))
                    out = use.get("output_tokens", 0)
                    if key in best and best[key][0] >= out:
                        continue
                    fam = family(msg.get("model", ""))
                    base = BASE[fam]
                    usd = (
                        use.get("input_tokens", 0) * base
                        + use.get("cache_creation_input_tokens", 0) * base * 1.25
                        + use.get("cache_read_input_tokens", 0)
                        * base
                        * CACHE_READ.get(fam, 0.05)
                        + out * base * 5
                    ) / 1e6
                    best[key] = (out, usd)
        except OSError:
            continue
    return sum(usd for _, usd in best.values())


def cached_spend():
    today = datetime.date.today().isoformat()
    try:
        with open(STATE) as handle:
            state = json.load(handle)
        if (
            state.get("day") == today
            and time.time() - state.get("at", 0) < CACHE_SECONDS
        ):
            return float(state["usd"])
    except (OSError, ValueError, KeyError):
        pass
    usd = spend_today()
    try:
        with open(STATE, "w") as handle:
            json.dump({"day": today, "at": time.time(), "usd": round(usd, 2)}, handle)
    except OSError:
        pass
    return usd


def main():
    if os.environ.get("CLAUDE_BUDGET_OFF") == "1":
        return
    if len(sys.argv) > 1 and sys.argv[1] == "--status":
        print(f"today ${spend_today():.0f} of ${CEILING:.0f}")
        return
    call = json.load(sys.stdin)
    tool = call.get("tool_name", "")
    if tool == "Bash":
        if not LAUNCH.search((call.get("tool_input") or {}).get("command", "")):
            return
    elif (
        tool not in ("Task", "Agent")
        or (call.get("tool_input") or {}).get("subagent_type") in REVIEWERS
    ):
        return
    usd = cached_spend()
    if usd < CEILING:
        return
    reason = (
        f"Budget brake: today's estimated spend is ${usd:.0f}, over the ${CEILING:.0f} daily ceiling. "
        "No new Claude subagents or Claude workers today, except a reviewer for a finished diff. "
        "The owner can approve this one launch at the prompt. For more, tell the owner what is left "
        "and roughly what it will cost, and ask for a new ceiling for today. Only after the owner "
        'says yes, write {"day": "YYYY-MM-DD", "usd": <approved>} to ~/.claude/budget-override.json. '
        "Never write that file without a yes from the owner in this conversation."
    )
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "ask",
                    "permissionDecisionReason": reason,
                }
            }
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:  # fail open
        pass
