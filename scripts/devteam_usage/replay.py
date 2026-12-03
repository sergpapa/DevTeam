"""Judges the two prompt-time hooks that have never run live, from real prompts.

`route-hint.sh` is fed every typed prompt of the window, in time order, as
Claude Code would feed it, with its state directory in a throwaway sandbox.
`peers.sh` cannot be replayed (its registry needs live sessions), so peer
overlap is measured instead: how often a prompt was typed while another
session on the same repository was alive by the hook's own `DT_LIVE` rule.
"""
import bisect
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

from .read import repo_key

HINT = re.compile(r"^DevTeam hint: .*?/devteam:([a-z0-9-]+)", re.M)
LIVE = dt.timedelta(seconds=1800)


def sandbox_env(base):
    """Environment that keeps every hook's state inside `base`."""
    env = dict(os.environ)
    env.pop("DEVTEAM_ROUTE_HINT", None)
    for name, sub in (("HOME", "home"), ("XDG_CACHE_HOME", "cache"), ("DEVTEAM_ROUTE_HINT_DIR", "route-hint"),
                      ("TMPDIR", "tmp")):
        path = os.path.join(base, sub)
        os.makedirs(path, exist_ok=True)
        env[name] = path
    return env


def call_hook(argv, data, env, cwd):
    """(stdout, outcome) of one hook call; outcome is 'ok', 'failed' or 'timeout'.

    A hung or failing hook must show up in the numbers, never crash a count
    that has already read minutes of transcripts.
    """
    try:
        timeout = float(os.environ.get("DEVTEAM_USAGE_HOOK_TIMEOUT") or 60)
    except ValueError:
        timeout = 60.0
    try:
        out = subprocess.run(argv, input=data, capture_output=True, env=env, cwd=cwd, timeout=timeout)
    except subprocess.TimeoutExpired:
        return b"", "timeout"
    return out.stdout, "ok" if out.returncode == 0 else "failed"


def route_hint(corpus, plugin_root, sh):
    """Hints per skill over the window's prompts, and how many named a skill the session called anyway."""
    hook = os.path.join(plugin_root, "hooks", "route-hint.sh")
    base = tempfile.mkdtemp(prefix="devteam-usage-replay-")
    try:
        env = sandbox_env(base)
        prompts = sorted(corpus.prompts.values(), key=lambda p: (p["ts"], str(p["session"])))
        hints, slash, timeouts, started = {}, 0, 0, time.perf_counter()
        for p in prompts:
            if p["text"].lstrip().startswith("/"):
                slash += 1
            payload = json.dumps({"session_id": p["session"], "transcript_path": os.path.join(base, "t.jsonl"),
                                  "cwd": base, "hook_event_name": "UserPromptSubmit", "prompt": p["text"]},
                                 ensure_ascii=False, separators=(",", ":"))
            stdout, outcome = call_hook([sh, hook], payload.encode("utf-8"), env, base)
            timeouts += outcome == "timeout"
            m = HINT.search(stdout.decode("utf-8", "replace"))
            if not m:
                continue
            row = hints.setdefault(m.group(1), {"hints": 0, "used_anyway": 0})
            row["hints"] += 1
            if called_after(corpus, p, "devteam:" + m.group(1)):
                row["used_anyway"] += 1
        elapsed = (time.perf_counter() - started) * 1000
        return {"prompts": len(prompts), "slash": slash, "timeouts": timeouts, "hints": hints,
                "ms_per_prompt": round(elapsed / len(prompts), 1) if prompts else 0}
    finally:
        shutil.rmtree(base, ignore_errors=True)


def called_after(corpus, prompt, skill):
    """True when the session called `skill` at or after the prompt: the hint would have been redundant."""
    return any(c["skill"] == skill and c["session"] == prompt["session"] and c["ts"] >= prompt["ts"]
               for c in corpus.skill_calls.values())


def peers_overlap(corpus):
    """Prompts typed while another session on the same repository was live (younger than 1,800 s)."""
    alive = {repo: {s: sorted(times) for s, times in sessions.items()} for repo, sessions in corpus.alive.items()}
    prompts, sessions = 0, set()
    for p in corpus.prompts.values():
        for other, times in alive.get(repo_key(p["cwd"]), {}).items():
            if other == p["session"]:
                continue
            i = bisect.bisect_right(times, p["ts"])
            if i and p["ts"] - times[i - 1] < LIVE:
                prompts += 1
                sessions.add(p["session"])
                break
    return {"prompts_with_live_peer": prompts, "sessions_with_live_peer": len(sessions)}
