"""Times every hook the plugin registers, on this machine, in a sandbox.

Transcripts log a hook only when it prints, times out or fails, so a silent
run, the common case, has no recorded duration. The only way to know what a
hook costs per event is to run it. Runs happen in a throwaway git repository
with HOME, XDG_CACHE_HOME and DEVTEAM_ROUTE_HINT_DIR inside it, so the peers
registry and the route-hint state of real sessions are never touched.
"""
import json
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import time

from .replay import call_hook, sandbox_env

RUNS = 10
SANDBOX_PREFIX = "devteam-usage-hooks-"
TOOL_EVENTS = {"PreToolUse", "PostToolUse"}
SCRIPT = re.compile(r"hooks/([A-Za-z0-9_.-]+\.sh)\b")


def registered(plugin_root):
    """(script, event, matcher, command) for every command hook in hooks/hooks.json."""
    with open(os.path.join(plugin_root, "hooks", "hooks.json"), encoding="utf-8") as f:
        config = json.load(f).get("hooks", {})
    for event, groups in config.items():
        for group in groups:
            for hook in group.get("hooks", []):
                if hook.get("type") == "command" and hook.get("command"):
                    m = SCRIPT.search(hook["command"])
                    yield (m.group(1) if m else "other", event, group.get("matcher"), hook["command"])


def tools_for(event, matcher):
    """The tool payloads to time: Bash stands for shell calls and Edit for file writes."""
    if event not in TOOL_EVENTS:
        return [None]
    names = set(matcher.split("|")) if matcher else {"Bash", "Edit"}
    return [t for t in ("Bash", "Edit") if t in names] or [None]


def payload(event, tool, repo):
    body = {"session_id": "devteam-usage-timing", "transcript_path": os.path.join(repo, "t.jsonl"),
            "cwd": repo, "hook_event_name": event}
    if event == "UserPromptSubmit":
        body["prompt"] = "Rename getUser to fetchUser."
    elif event == "SessionStart":
        body["source"] = "startup"
    elif event == "SessionEnd":
        body["reason"] = "exit"
    if tool == "Bash":
        body.update(tool_name="Bash", tool_input={"command": "ls"})
    elif tool == "Edit":
        body.update(tool_name="Edit", tool_input={"file_path": os.path.join(repo, "notes.txt"),
                                                  "old_string": "a", "new_string": "b"})
    return json.dumps(body).encode("utf-8")


def median_ms(argv, data, env, cwd, runs=RUNS):
    """(median milliseconds, failures): a run that exits non-zero or times out is a failure."""
    times, failures = [], 0
    for _ in range(runs):
        start = time.perf_counter()
        _, outcome = call_hook(argv, data, env, cwd)
        times.append((time.perf_counter() - start) * 1000)
        failures += outcome != "ok"
    return round(statistics.median(times), 1), failures


def time_hooks(plugin_root, sh):
    """{"baseline_ms": .., "runs": [{"script", "event", "matcher", "tool", "ms_median"}, ...]}."""
    base = tempfile.mkdtemp(prefix=SANDBOX_PREFIX)
    try:
        env = sandbox_env(base)
        env["CLAUDE_PLUGIN_ROOT"] = os.path.abspath(plugin_root)
        repo = os.path.join(base, "repo")
        os.makedirs(repo)
        env["CLAUDE_PROJECT_DIR"] = repo
        subprocess.run(["git", "init", "-q", repo], capture_output=True, env=env, timeout=60)
        with open(os.path.join(repo, "notes.txt"), "w") as f:
            f.write("a\n")
        runs = []
        for n, (script, event, matcher, command) in enumerate(registered(plugin_root)):
            # Through `sh -c` on Windows, the command's embedded quotes are re-split by the
            # argv round trip and every hook exits 2 at once; a file keeps them intact.
            wrapper = os.path.join(base, "command-%d.sh" % n)
            with open(wrapper, "w", encoding="utf-8", newline="\n") as f:
                f.write(command + "\n")
            for tool in tools_for(event, matcher):
                ms, failures = median_ms([sh, wrapper], payload(event, tool, repo), env, repo)
                runs.append({"script": script, "event": event, "matcher": matcher, "tool": tool,
                             "ms_median": ms, "failures": failures})
        return {"baseline_ms": median_ms([sh, "-c", "exit 0"], b"", env, repo)[0], "runs": runs}
    finally:
        shutil.rmtree(base, ignore_errors=True)
