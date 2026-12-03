"""devteam-session.sh: register, status, claim, lock (docs/specs/parallel-sessions.md B, E).

Each test pins one rule that two sessions depend on to avoid colliding: a slice
or the merge lock has exactly one live holder, a dead holder's hold lapses, and
a session never sees itself as its own peer. A bug in any of these either lets
two sessions build or merge the same thing, or blocks one forever behind a
session that no longer exists.
"""
import os
import unittest

from peers.harness import RepoCase, T, LIVE, LOCK_EXPIRE, fwd


class Identity(RepoCase):
    def test_no_session_id_exits_2(self):
        r = self.cli(None, "status")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_claude_code_session_id_is_the_fallback(self):
        env_sid = "from-env"
        import subprocess
        from peers.harness import SH, CLI, clean_env
        env = clean_env()
        env["CLAUDE_CODE_SESSION_ID"] = env_sid
        env["DEVTEAM_NOW"] = str(T)
        r = subprocess.run([SH, CLI, "register", "--name", "envy", "--slice", "s1", "--stage", "0"],
                           cwd=self.root, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.record(env_sid)["name"], "envy")


class RegisterAndStatus(RepoCase):
    def test_status_without_registry_says_no_peers_and_names_main(self):
        lines = self.status("a")
        self.assertEqual(lines[0], "no peers")
        self.assertEqual(lines[-1], "main " + fwd(self.root))

    def test_record_is_one_json_line_with_the_pinned_keys_in_order(self):
        self.register("a", "alpha", slice_="s1", stage="st-qz")
        with open(os.path.join(self.registry, "sessions", "a.json"), encoding="utf-8") as f:
            text = f.read()
        self.assertLessEqual(text.count("\n"), 1)
        self.assertEqual(self.record("a"), {
            "session_id": "a", "name": "alpha", "worktree": fwd(self.root), "branch": "main",
            "slice": "s1", "stage": "st-qz", "heartbeat": T})
        self.assertEqual(list(self.record("a")), ["session_id", "name", "worktree", "branch", "slice", "stage", "heartbeat"])

    def test_status_from_a_worktree_names_the_main_checkout(self):
        wt = self.worktree("slice/s2")
        self.assertEqual(self.status("a", cwd=wt)[-1], "main " + fwd(self.root))

    def test_a_session_is_not_its_own_peer(self):
        self.register("a", "alpha")
        self.assertEqual(self.status("a")[0], "no peers")

    def test_peer_line_names_slice_stage_branch_worktree(self):
        self.register("a", "alpha", slice_="s1", stage="3")
        lines = self.status("b")
        self.assertIn("peer alpha slice=s1 stage=3 branch=main worktree=" + fwd(self.root), lines)

    def test_registry_is_shared_across_worktrees(self):
        wt = self.worktree("slice/s2")
        self.register("b", "beta", slice_="s2", cwd=wt)
        lines = self.status("a", cwd=self.root)
        self.assertIn("peer beta slice=s2 stage=0 branch=slice/s2 worktree=" + fwd(wt), lines)
        self.assertFalse(os.path.exists(os.path.join(wt, ".git", "devteam")))

    def test_peer_older_than_30_minutes_is_not_live(self):
        self.register("a", "alpha")
        self.assertEqual(self.status("b", now=T + LIVE + 1)[0], "no peers")
        self.assertTrue(any(l.startswith("peer alpha") for l in self.status("b", now=T + LIVE - 1)))

    def test_reregister_updates_instead_of_duplicating(self):
        self.register("a", "alpha", slice_="s1")
        self.register("a", "alpha", slice_="s2", stage="2")
        peers = [l for l in self.status("b") if l.startswith("peer ")]
        self.assertEqual(peers, ["peer alpha slice=s2 stage=2 branch=main worktree=" + fwd(self.root)])

    def test_heartbeat_without_record_fails(self):
        self.assertEqual(self.cli("a", "heartbeat").returncode, 1)

    def test_heartbeat_keeps_a_session_live(self):
        self.register("a", "alpha")
        self.assertEqual(self.cli("a", "heartbeat", now=T + 1000).returncode, 0)
        self.assertTrue(any(l.startswith("peer alpha") for l in self.status("b", now=T + LIVE + 500)))


class BadInput(RepoCase):
    def test_unknown_subcommand_and_missing_flags_exit_2(self):
        self.assertEqual(self.cli("a", "frobnicate").returncode, 2)
        self.assertEqual(self.cli("a").returncode, 2)
        self.assertEqual(self.cli("a", "register", "--name", "alpha").returncode, 2)

    def test_slice_slugs_cannot_escape_the_claims_folder(self):
        self.register("a", "alpha")
        for bad in ("../x", "", "a/b", "..", "x y"):
            with self.subTest(slug=bad):
                self.assertEqual(self.cli("a", "claim", bad).returncode, 2)
        self.assertFalse(os.path.exists(os.path.join(self.registry, "x")))
        self.assertEqual(os.listdir(os.path.join(self.registry, "claims")) if os.path.isdir(os.path.join(self.registry, "claims")) else [], [])

    def test_quotes_and_backslashes_in_fields_keep_the_record_valid(self):
        self.register("a", 'my "odd" \\ name [ab12]', slice_="s1", stage='say "hi"')
        rec = self.record("a")  # json.loads succeeds
        self.assertNotIn('"', rec["name"])
        self.assertNotIn("\\", rec["name"])
        self.assertIn("my", rec["name"])
        self.assertIn("[ab12]", rec["name"])


class Concurrency(RepoCase):
    """mkdir is the whole point: N sessions racing for one slice or the lock, one wins."""

    def race(self, *verb, n=6):
        import subprocess
        from peers.harness import SH, CLI, clean_env
        for i in range(n):
            self.register("r%d" % i, "racer%d" % i)
        procs = []
        for i in range(n):
            env = clean_env()
            env["DEVTEAM_SESSION_ID"] = "r%d" % i
            env["DEVTEAM_NOW"] = str(T)
            procs.append(subprocess.Popen([SH, CLI, *verb], cwd=self.root, env=env,
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        return [p.wait(timeout=60) for p in procs]

    def test_exactly_one_racer_claims_the_slice(self):
        codes = self.race("claim", "s1")
        self.assertEqual(sorted(codes), [0] + [1] * (len(codes) - 1), codes)

    def test_exactly_one_racer_takes_the_lock(self):
        codes = self.race("lock")
        self.assertEqual(sorted(codes), [0] + [1] * (len(codes) - 1), codes)


class Claim(RepoCase):
    def test_claim_and_lock_need_a_record(self):
        for verb in (("claim", "s1"), ("lock",)):
            with self.subTest(verb=verb[0]):
                r = self.cli("a", *verb)
                self.assertEqual(r.returncode, 1)
                self.assertIn("register", r.stdout + r.stderr)

    def test_first_claim_wins_second_fails_naming_owner(self):
        self.register("a", "alpha")
        self.register("b", "beta")
        self.assertEqual(self.cli("a", "claim", "s1").returncode, 0)
        r = self.cli("b", "claim", "s1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("alpha", r.stdout + r.stderr)

    def test_claiming_your_own_slice_again_succeeds(self):
        self.register("a", "alpha")
        self.cli("a", "claim", "s1")
        self.assertEqual(self.cli("a", "claim", "s1").returncode, 0)

    def test_claim_of_a_dead_owner_can_be_taken(self):
        self.register("a", "alpha")
        self.cli("a", "claim", "s1")
        self.register("b", "beta", now=T + LIVE + 1)
        self.assertEqual(self.cli("b", "claim", "s1", now=T + LIVE + 1).returncode, 0)
        self.assertIn("claim s1 beta", self.status("c", now=T + LIVE + 1))

    def test_release_only_by_owner(self):
        self.register("a", "alpha")
        self.register("b", "beta")
        self.cli("a", "claim", "s1")
        self.assertEqual(self.cli("b", "release", "s1").returncode, 1)
        self.assertEqual(self.cli("a", "release", "s1").returncode, 0)
        self.assertEqual(self.cli("b", "claim", "s1").returncode, 0)

    def test_release_of_unclaimed_slice_succeeds(self):
        self.register("a", "alpha")
        self.assertEqual(self.cli("a", "release", "nothing").returncode, 0)

    def test_status_lists_claims(self):
        self.register("a", "alpha")
        self.cli("a", "claim", "s1")
        self.assertIn("claim s1 alpha", self.status("b"))


class MergeLock(RepoCase):
    def test_lock_has_one_holder(self):
        self.register("a", "alpha")
        self.register("b", "beta")
        self.assertEqual(self.cli("a", "lock").returncode, 0)
        r = self.cli("b", "lock")
        self.assertEqual(r.returncode, 1)
        self.assertIn("alpha", r.stdout + r.stderr)
        self.assertIn("lock alpha", self.status("b"))

    def test_unlock_only_by_holder_then_lock_is_free(self):
        self.register("a", "alpha")
        self.register("b", "beta")
        self.cli("a", "lock")
        self.assertEqual(self.cli("b", "unlock").returncode, 1)
        self.assertEqual(self.cli("a", "unlock").returncode, 0)
        self.assertEqual(self.cli("b", "lock").returncode, 0)

    def test_lock_of_a_dead_holder_can_be_taken(self):
        self.register("a", "alpha")
        self.cli("a", "lock")
        self.register("b", "beta", now=T + LIVE + 1)
        self.assertEqual(self.cli("b", "lock", now=T + LIVE + 1).returncode, 0)

    def test_lock_older_than_two_hours_can_be_taken_even_from_a_live_holder(self):
        self.register("a", "alpha")
        self.cli("a", "lock")
        self.cli("a", "heartbeat", now=T + LOCK_EXPIRE - 100)
        self.register("b", "beta", now=T + LOCK_EXPIRE - 100)
        self.assertEqual(self.cli("b", "lock", now=T + LOCK_EXPIRE - 100).returncode, 1)
        self.assertEqual(self.cli("b", "lock", now=T + LOCK_EXPIRE + 1).returncode, 0)


if __name__ == "__main__":
    unittest.main()
