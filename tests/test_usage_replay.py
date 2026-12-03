"""`usage.py count`: route-hint replay, peer overlap and hook timing
(docs/specs/free-measurement.md criteria 8-10)."""
import json
import os
import stat
import subprocess
import tempfile

from usage.fixtures import ROOT, UsageCase, ts, usage

DEBUG = "The build broke and I cannot tell why."
QUIET = "Rename getUser to fetchUser."
SANDBOX = "devteam-usage-hooks-"


def tree(path):
    """Every file and directory under `path`, as relative paths; empty when it does not exist."""
    found = set()
    for dirpath, dirs, files in os.walk(path):
        for name in dirs + files:
            found.add(os.path.relpath(os.path.join(dirpath, name), path))
    return found


def shared_state():
    """Paths under the real per-user caches and this repo's peers registry.

    Live DevTeam sessions write here at any time, so tests look only for
    entries named after this run's own session ids, never for any change.
    """
    home_cache = os.path.join(os.path.expanduser("~"), ".cache", "devteam")
    xdg = os.environ.get("XDG_CACHE_HOME")
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip()
    found = tree(home_cache) | (tree(os.path.join(xdg, "devteam")) if xdg else set())
    return found | (tree(os.path.join(common, "devteam")) if common else set())


def watched():
    """State only this script could change: its temp dirs, the repo root, tests/ and the cwd."""
    tmp = {n for n in os.listdir(tempfile.gettempdir()) if n.startswith(("devteam-usage", "route-hint"))}
    return {"tmp": tmp, "root": set(os.listdir(ROOT)), "tests": set(os.listdir(os.path.join(ROOT, "tests"))),
            "cwd": set(os.listdir(os.getcwd()))}


def leaked(session_ids):
    """Shared-state entries named after any of these session ids."""
    return sorted(p for p in shared_state() for sid in session_ids if sid in p)


class Replay(UsageCase):
    def test_replay_is_off_unless_asked(self):
        self.t.prompt("p", "s1", DEBUG, ts(10))
        self.assertIsNone(self.count()["route_hint_replay"])

    def test_hints_counted_per_skill(self):
        self.t.prompt("p", "s1", DEBUG, ts(10))
        self.t.prompt("p", "s2", DEBUG, ts(9))
        self.t.prompt("p", "s3", QUIET, ts(8))
        rep = self.count("--replay-route-hint")["route_hint_replay"]
        self.assertEqual(rep["prompts"], 3)
        self.assertEqual(rep["hints"], {"debug": {"hints": 2, "used_anyway": 0}})
        self.assertGreater(rep["ms_per_prompt"], 0)

    def test_quiet_prompts_give_no_hint(self):
        self.t.prompt("p", "s1", QUIET, ts(10))
        self.t.prompt("p", "s1", "What does this regex do?", ts(9))
        rep = self.count("--replay-route-hint")["route_hint_replay"]
        self.assertEqual((rep["prompts"], rep["hints"]), (2, {}))

    def test_once_per_skill_per_session_holds_in_replay(self):
        self.t.prompt("p", "s1", DEBUG, ts(10))
        self.t.prompt("p", "s1", "It broke again and I have no idea why.", ts(9))
        rep = self.count("--replay-route-hint")["route_hint_replay"]
        self.assertEqual(rep["hints"]["debug"]["hints"], 1)

    def test_prompts_replay_in_time_order_across_files(self):
        """The later prompt is written first. Only in time order does the session's single
        hint land on the earlier prompt, before the skill call, so it counts as used anyway."""
        self.t.prompt("p", "s1", "Weird: it broke and I cannot tell why.", ts(5))
        self.t.skill_call("p", "s1", ts(7), "devteam:debug")
        self.t.prompt("pfork", "s1", DEBUG, ts(10))
        rep = self.count("--replay-route-hint")["route_hint_replay"]
        self.assertEqual(rep["hints"]["debug"], {"hints": 1, "used_anyway": 1})

    def test_used_anyway_needs_the_same_skill_after_the_prompt(self):
        self.t.skill_call("p", "s1", ts(20), "devteam:debug")
        self.t.prompt("p", "s1", DEBUG, ts(10))
        self.t.prompt("p", "s2", DEBUG, ts(10))
        self.t.skill_call("p", "s2", ts(8), "devteam:debug")
        self.t.prompt("p", "s3", DEBUG, ts(10))
        self.t.skill_call("p", "s3", ts(8), "devteam:feature")
        rep = self.count("--replay-route-hint")["route_hint_replay"]
        self.assertEqual(rep["hints"]["debug"], {"hints": 3, "used_anyway": 1},
                         "s1 called it before the prompt, s3 called another skill")

    def test_slash_prompts_are_counted_and_silent(self):
        self.t.prompt("p", "s1", "  /devteam:debug " + DEBUG, ts(10))
        rep = self.count("--replay-route-hint")["route_hint_replay"]
        self.assertEqual((rep["prompts"], rep["slash"], rep["hints"]), (1, 1, {}))

    def test_hostile_prompts_do_not_break_the_replay(self):
        for i, text in enumerate(["\"quoted\" and \\ backslash", "line\nbreak", "café", "x" * 20000]):
            self.t.prompt("p", "h%d" % i, text, ts(10 - i))
        self.t.prompt("p", "h-dots", DEBUG, ts(1), sessionId="../../etc")
        self.t.prompt("p", "h-space", DEBUG, ts(1), sessionId="a session with spaces")
        before = tree(self.tmp)
        rep = self.count("--replay-route-hint")["route_hint_replay"]
        self.assertEqual(rep["prompts"], 6)
        self.assertEqual(rep["hints"]["debug"]["hints"], 2)
        self.assertEqual(tree(self.tmp), before, "no state file escapes next to the transcripts")

    def test_replay_writes_no_state_outside_a_temp_dir(self):
        self.t.prompt("p", "replay-probe-session", DEBUG, ts(10))
        self.t.prompt("p", "replay-probe-2", DEBUG, ts(9), sessionId="../../escape")
        before = watched()
        rep = self.count("--replay-route-hint")["route_hint_replay"]
        self.assertEqual(rep["hints"]["debug"]["hints"], 2, "the replay ran")
        self.assertEqual(watched(), before)
        self.assertEqual(leaked(["replay-probe-session", "escape"]), [])
        self.assertFalse(os.path.exists(os.path.join(ROOT, "=")), "no stray HOME directory in the repo")

    def test_used_anyway_needs_the_devteam_skill_not_a_same_named_one(self):
        self.t.prompt("p", "s1", DEBUG, ts(10))
        self.t.skill_call("p", "s1", ts(8), "other:debug")
        self.t.skill_call("p", "s1", ts(7), "debug")
        rep = self.count("--replay-route-hint")["route_hint_replay"]
        self.assertEqual(rep["hints"]["debug"], {"hints": 1, "used_anyway": 0})


class PeerOverlap(UsageCase):
    def test_prompt_with_another_live_session_on_the_same_repo(self):
        self.t.prompt("p1", "a", "first", ts(100), cwd="C:\\Repo\\one")
        self.t.prompt("p2", "b", "second", ts(80), cwd="c:/repo/one/.claude/worktrees/wt")
        peers = self.count()["peers_overlap"]
        self.assertEqual(peers, {"prompts_with_live_peer": 1, "sessions_with_live_peer": 1})

    def test_silent_cases_paired(self):
        """Same timings, but another repo, or the peer's last record over 1,800 s old."""
        self.t.prompt("p1", "a", "first", ts(100), cwd="C:\\Repo\\one")
        self.t.prompt("p2", "b", "second", ts(80), cwd="C:\\Repo\\two")
        self.t.prompt("p3", "c", "third", ts(200), cwd="C:\\Repo\\three")
        self.t.prompt("p4", "d", "fourth", ts(169), cwd="C:\\Repo\\three")
        self.assertEqual(self.count()["peers_overlap"], {"prompts_with_live_peer": 0, "sessions_with_live_peer": 0})

    def test_a_peers_assistant_record_counts_as_alive(self):
        self.t.prompt("p1", "a", "first", ts(100), cwd="C:\\Repo\\one")
        self.t.assistant("p1", "a", ts(50), usage(), cwd="C:\\Repo\\one")
        self.t.prompt("p1", "b", "second", ts(40), cwd="C:\\Repo\\one")
        self.t.prompt("p1", "a", "third", ts(30), cwd="C:\\Repo\\one")
        self.assertEqual(self.count()["peers_overlap"], {"prompts_with_live_peer": 2, "sessions_with_live_peer": 2})

    def test_live_means_under_1800_seconds(self):
        self.t.prompt("p1", "a", "first", ts(100), cwd="C:\\Repo\\one")
        self.t.prompt("p1", "b", "1799 s later", ts(100 - 29 - 59 / 60), cwd="C:\\Repo\\one")
        self.t.prompt("p2", "c", "first", ts(300), cwd="C:\\Repo\\two")
        self.t.prompt("p2", "d", "1800 s later", ts(270), cwd="C:\\Repo\\two")
        self.assertEqual(self.count()["peers_overlap"], {"prompts_with_live_peer": 1, "sessions_with_live_peer": 1})

    def test_a_subagent_record_keeps_its_session_alive(self):
        self.t.prompt("p1", "a", "first", ts(100), cwd="C:\\Repo\\one")
        self.t.subagent("p1", "a", "x1", "Explore", "Find it.", [(ts(50), usage())], cwd="C:\\Repo\\one")
        self.t.prompt("p1", "b", "second", ts(40), cwd="C:\\Repo\\one")
        self.assertEqual(self.count()["peers_overlap"], {"prompts_with_live_peer": 1, "sessions_with_live_peer": 1})

    def test_a_future_record_is_not_a_live_peer(self):
        self.t.prompt("p1", "a", "first", ts(100), cwd="C:\\Repo\\one")
        self.t.prompt("p1", "b", "second", ts(90), cwd="C:\\Repo\\one")
        peers = self.count()["peers_overlap"]
        self.assertEqual(peers, {"prompts_with_live_peer": 1, "sessions_with_live_peer": 1},
                         "a's prompt came before b existed")


HOOK = """#!/bin/sh
payload=$(cat)
inside=$(git rev-parse --is-inside-work-tree 2>/dev/null || echo no)
printf '%s|%s|%s|%s|%s|%s\\n' "$(pwd)" "$HOME" "$XDG_CACHE_HOME" "$DEVTEAM_ROUTE_HINT_DIR" "$inside" "$payload" >> "$CLAUDE_PLUGIN_ROOT/log"
"""


class HookTiming(UsageCase):
    def plugin(self):
        root = os.path.join(self.tmp, "plugin")
        os.makedirs(os.path.join(root, "hooks"))
        path = os.path.join(root, "hooks", "probe.sh")
        with open(path, "w", newline="\n") as f:
            f.write(HOOK)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        cmd = {"type": "command", "command": "\"${CLAUDE_PLUGIN_ROOT}\"/hooks/probe.sh", "timeout": 10}
        hooks = {"hooks": {"UserPromptSubmit": [{"hooks": [cmd]}],
                           "PreToolUse": [{"matcher": "Bash|Edit|Write", "hooks": [cmd]}]}}
        with open(os.path.join(root, "hooks", "hooks.json"), "w") as f:
            json.dump(hooks, f)
        return root

    def test_timing_is_off_unless_asked(self):
        self.assertIsNone(self.count()["hook_timing"])

    def test_each_registered_hook_runs_ten_times_per_event_and_tool(self):
        root = self.plugin()
        timing = self.count("--time-hooks", "--plugin-root", root)["hook_timing"]
        self.assertGreater(timing["baseline_ms"], 0)
        got = sorted((r["script"], r["event"], r["tool"], r["matcher"]) for r in timing["runs"])
        self.assertEqual(got, [("probe.sh", "PreToolUse", "Bash", "Bash|Edit|Write"),
                               ("probe.sh", "PreToolUse", "Edit", "Bash|Edit|Write"),
                               ("probe.sh", "UserPromptSubmit", None, None)])
        self.assertTrue(all(r["ms_median"] > 0 for r in timing["runs"]))
        with open(os.path.join(root, "log"), encoding="utf-8") as f:
            lines = [l.rstrip("\n").split("|", 5) for l in f]
        self.assertEqual(len(lines), 30)
        events = [json.loads(l[5]).get("hook_event_name") for l in lines]
        self.assertEqual(events.count("UserPromptSubmit"), 10)
        tools = [json.loads(l[5]).get("tool_name") for l in lines]
        self.assertEqual((tools.count("Bash"), tools.count("Edit")), (10, 10))

    def test_hooks_run_isolated_from_the_real_home_and_repo(self):
        root = self.plugin()
        before = watched()
        self.count("--time-hooks", "--plugin-root", root)
        self.assertEqual(watched()["tmp"], before["tmp"], "the sandbox is removed afterwards")
        with open(os.path.join(root, "log"), encoding="utf-8") as f:
            for line in f:
                cwd, h, xdg, rh, inside, _ = line.split("|", 5)
                self.assertEqual(inside, "true", "cwd is a git repository")
                for value in (cwd, h, xdg, rh):
                    self.assertIn(SANDBOX, value, "cwd, HOME and the state dirs live in the sandbox")

    def test_the_real_plugin_hooks_are_timed_by_default(self):
        before = watched()
        timing = self.count("--time-hooks")["hook_timing"]
        self.assertEqual(watched(), before, "no temp or repo file changes")
        self.assertEqual(leaked(["devteam-usage-timing"]), [], "no registry or state entry for the timing session")
        scripts = {r["script"] for r in timing["runs"]}
        self.assertTrue({"peers.sh", "route-hint.sh", "money-gate.sh", "config-guard.sh"} <= scripts, scripts)
        self.assertFalse(os.path.exists(os.path.join(ROOT, "=")))
