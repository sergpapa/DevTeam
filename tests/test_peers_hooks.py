"""peers.sh: presence line, heartbeat, path guard (docs/specs/parallel-sessions.md A, C).

The presence line is how a session learns a peer exists without spending a
model call; the guard is the mechanical floor when that lesson is ignored. A
silent miss here is the bug the slice exists to fix (two sessions editing one
checkout); a false ask on a session's own files teaches the user to click
through the prompt.
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

from peers.harness import RepoCase, ROOT, SH, HOOK, T, LIVE, ASK_PREFIX, clean_env, fwd


class Presence(RepoCase):
    def test_no_registry_is_silent(self):
        self.assertEqual(self.hook("UserPromptSubmit", "a", self.root), "")

    def test_outside_git_is_silent(self):
        outside = tempfile.mkdtemp(prefix="peers-nogit-")
        try:
            self.assertEqual(self.hook("UserPromptSubmit", "a", outside), "")
        finally:
            shutil.rmtree(outside, ignore_errors=True)

    def test_one_line_per_live_peer_naming_slice_stage_worktree(self):
        wt = self.worktree("slice/s2")
        self.register("b", "beta", slice_="s2", stage="st-qz", cwd=wt)
        for event in ("UserPromptSubmit", "SessionStart"):
            with self.subTest(event=event):
                out = self.hook(event, "a", self.root).strip().splitlines()
                self.assertEqual(len(out), 1, out)
                for part in ("beta", "s2", "st-qz", fwd(wt)):
                    self.assertIn(part, out[0])

    def test_own_record_and_dead_peers_are_not_listed(self):
        self.register("a", "alpha")
        self.register("c", "gamma", now=T - LIVE - 1)
        self.assertEqual(self.hook("UserPromptSubmit", "a", self.root), "")

    def test_found_from_a_subdirectory_and_from_a_worktree(self):
        self.register("b", "beta")
        sub = os.path.join(self.root, "src", "deep")
        os.makedirs(sub)
        wt = self.worktree("slice/s3")
        for cwd in (sub, wt):
            with self.subTest(cwd=cwd):
                self.assertIn("beta", self.hook("UserPromptSubmit", "a", cwd))


class Heartbeat(RepoCase):
    def alive_for_peer(self, now):
        return any(l.startswith("peer alpha") for l in self.status("b", now=now))

    EVENTS = [
        ("UserPromptSubmit", {}),
        ("SessionStart", {}),
        ("PreToolUse", {"tool_name": "Bash", "tool_input": {"command": "ls"}}),
        ("PreToolUse", {"tool_name": "PowerShell", "tool_input": {"command": "ls"}}),
        ("PreToolUse", {"tool_name": "Write", "tool_input": {"file_path": "x.txt", "content": "x"}}),
        ("PreToolUse", {"tool_name": "Edit", "tool_input": {"file_path": "x.txt", "old_string": "a", "new_string": "b"}}),
        ("PreToolUse", {"tool_name": "MultiEdit", "tool_input": {"file_path": "x.txt", "edits": []}}),
    ]

    def test_every_hooked_event_refreshes_an_old_heartbeat(self):
        for event, extra in self.EVENTS:
            with self.subTest(event=event, tool=extra.get("tool_name")):
                self.register("a", "alpha")
                self.hook(event, "a", self.root, now=T + 1000, **extra)
                self.assertEqual(self.record("a")["heartbeat"], T + 1000)
                self.assertTrue(self.alive_for_peer(T + LIVE + 500))

    def test_heartbeat_younger_than_60_seconds_is_not_rewritten(self):
        for event, extra in self.EVENTS:
            with self.subTest(event=event, tool=extra.get("tool_name")):
                self.register("a", "alpha")
                self.hook(event, "a", self.root, now=T + 30, **extra)
                self.assertEqual(self.record("a")["heartbeat"], T)

    def test_other_tools_do_not_refresh(self):
        self.register("a", "alpha")
        self.hook("PreToolUse", "a", self.root, now=T + 1000, tool_name="Read", tool_input={"file_path": "x"})
        self.assertEqual(self.record("a")["heartbeat"], T)

    def test_hook_never_creates_a_record(self):
        self.register("b", "beta")
        self.hook("UserPromptSubmit", "a", self.root)
        self.assertFalse(os.path.exists(os.path.join(self.registry, "sessions", "a.json")))


class Guard(RepoCase):
    def asks(self, out, *names):
        self.assertTrue(out.startswith(ASK_PREFIX), out)
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "ask")
        for n in names:
            self.assertIn(n, decision["permissionDecisionReason"])

    def setUp(self):
        super().setUp()
        self.wt = self.worktree("slice/s2")
        self.register("a", "alpha", slice_="s1")
        self.register("b", "beta", slice_="s2", cwd=self.wt)

    def test_edit_in_a_peers_worktree_asks_naming_peer_and_slice(self):
        for tool in ("Edit", "Write", "MultiEdit"):
            with self.subTest(tool=tool):
                self.asks(self.edit("b", self.wt, os.path.join(self.root, "README.md"), tool=tool), "alpha", "s1")

    def test_edit_in_own_worktree_is_silent(self):
        self.assertEqual(self.edit("b", self.wt, os.path.join(self.wt, "README.md")), "")
        self.assertEqual(self.edit("a", self.root, os.path.join(self.root, "README.md")), "")

    def test_relative_and_forward_slash_paths(self):
        self.asks(self.edit("a", self.root, fwd(os.path.join(self.wt, "src", "x.py"))), "beta")
        self.assertEqual(self.edit("a", self.root, "src\\x.py"), "")
        self.asks(self.edit("a", self.root, "..\\slice-s2\\x.py"), "beta")
        self.asks(self.edit("b", self.wt, "../repo/README.md"), "alpha")

    def test_nested_worktree_belongs_to_its_own_session(self):
        nested = self.worktree("slice/s3", path=os.path.join(self.root, ".claude", "worktrees", "c"))
        self.register("c", "gamma", slice_="s3", cwd=nested)
        self.assertEqual(self.edit("c", nested, os.path.join(nested, "README.md")), "")
        self.asks(self.edit("a", self.root, os.path.join(nested, "README.md")), "gamma", "s3")

    def test_unregistered_session_in_nested_worktree_is_not_asked(self):
        nested = self.worktree("slice/s4", path=os.path.join(self.root, ".claude", "worktrees", "d"))
        self.assertEqual(self.edit("d", nested, os.path.join(nested, "README.md")), "")

    def test_two_sessions_in_one_checkout_both_get_asked(self):
        self.register("c", "gamma", slice_="s3")
        self.asks(self.edit("a", self.root, os.path.join(self.root, "README.md")), "gamma")
        self.asks(self.edit("c", self.root, os.path.join(self.root, "README.md")), "alpha")

    def test_dead_peer_does_not_guard(self):
        self.assertEqual(self.edit("b", self.wt, os.path.join(self.root, "README.md"), now=T + LIVE + 1), "")

    def test_other_tools_are_silent(self):
        out = self.hook("PreToolUse", "b", self.wt, tool_name="Read", tool_input={"file_path": os.path.join(self.root, "README.md")})
        self.assertEqual(out, "")
        out = self.hook("PreToolUse", "b", self.wt, tool_name="Bash", tool_input={"command": "rm README.md"})
        self.assertEqual(out, "")

    def test_bad_payloads_exit_0_and_print_nothing(self):
        for stdin in ("", "not json", "{", '{"hook_event_name":"PreToolUse","tool_name":"Edit"}'):
            with self.subTest(stdin=stdin):
                r = subprocess.run([SH, HOOK], input=stdin, env=clean_env(), cwd=self.root,
                                   capture_output=True, text=True, timeout=60)
                self.assertEqual((r.returncode, r.stdout), (0, ""))
        out = self.hook("PreToolUse", "b", self.wt, tool_name="Edit", tool_input={"old_string": "a"})
        self.assertEqual(out, "")


class SpacesAndQuotes(RepoCase):
    """A worktree path with a space and a peer name with quotes must keep the ask valid JSON."""

    def test_ask_stays_valid_json(self):
        wt = self.worktree("slice/s2", path=os.path.join(self.tmp, "my work tree"))
        self.register("b", 'odd "name" \\ x', slice_="s2", cwd=wt)
        self.register("a", "alpha")
        out = self.edit("a", self.root, os.path.join(wt, "README.md"))
        reason = json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("odd", reason)
        self.assertIn("s2", reason)
        self.assertIn("my work tree", self.hook("UserPromptSubmit", "a", self.root))


class Speed(RepoCase):
    """Criterion A2. Runs are interleaved with the baseline and the minimums are
    compared, so a Defender scan or a cold cache lands on both sides, not one."""

    def overhead_ms(self, payload, runs=12):
        empty = os.path.join(self.tmp, "empty.sh")
        with open(empty, "w") as f:
            f.write(":\n")
        env = clean_env()
        env["DEVTEAM_NOW"] = str(T)
        stdin = json.dumps(payload)

        def once(argv):
            start = time.perf_counter()
            subprocess.run(argv, input=stdin, env=env, cwd=self.root, capture_output=True, text=True)
            return (time.perf_counter() - start) * 1000

        once([SH, empty]), once([SH, HOOK])  # warm-up, discarded
        base, hook = [], []
        for _ in range(runs):
            base.append(once([SH, empty]))
            hook.append(once([SH, HOOK]))
        return min(hook) - min(base), min(hook), min(base)

    def test_hot_paths_add_under_50_ms_with_five_records(self):
        for i in range(5):
            self.register("p%d" % i, "peer%d" % i)
        self.register("a", "alpha")
        cases = {
            "prompt": {"hook_event_name": "UserPromptSubmit"},
            "bash": {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}},
            "edit": {"hook_event_name": "PreToolUse", "tool_name": "Edit",
                     "tool_input": {"file_path": os.path.join(self.root, "README.md"), "old_string": "a", "new_string": "b"}},
        }
        for label, extra in cases.items():
            with self.subTest(path=label):
                over, hook, base = self.overhead_ms({"session_id": "a", "cwd": self.root, **extra})
                self.assertLess(over, 50, "%s: hook %.0f ms vs baseline %.0f ms" % (label, hook, base))


class Registration(unittest.TestCase):
    def test_hooks_json_runs_peers_on_the_pinned_events(self):
        with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as f:
            hooks = json.load(f)["hooks"]

        def runs_peers(entries):
            return [e for e in entries if any("peers.sh" in h["command"] for h in e["hooks"])]

        for event in ("SessionStart", "UserPromptSubmit"):
            self.assertTrue(runs_peers(hooks.get(event, [])), event)
        pre = runs_peers(hooks.get("PreToolUse", []))
        self.assertEqual(len(pre), 1)
        self.assertEqual(set(pre[0]["matcher"].split("|")), {"Bash", "PowerShell", "Write", "Edit", "MultiEdit"})
        for event in ("SessionStart", "UserPromptSubmit", "PreToolUse"):
            for entry in runs_peers(hooks[event]):
                for h in entry["hooks"]:
                    self.assertEqual(h["command"], '"${CLAUDE_PLUGIN_ROOT}"/hooks/peers.sh')
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "hooks", "peers.sh")))


if __name__ == "__main__":
    unittest.main()
