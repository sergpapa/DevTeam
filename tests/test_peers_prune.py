"""devteam-session.sh prune: no leftovers, no lost work (docs/specs/parallel-sessions.md F).

The user's requirement: finished and dead sessions must not leave registry
entries, claims, locks, worktrees or branches behind. The opposite failure is
worse, so it is pinned just as hard: prune must never delete unmerged commits,
uncommitted changes, a live session's branch, or a branch outside `slice/*`.
"""
import os
import unittest

from peers.harness import RepoCase, T, EXPIRE, LIVE, LOCK_EXPIRE, git


class Registry(RepoCase):
    def test_nothing_to_remove_is_silent_and_removes_nothing(self):
        self.register("a", "alpha")
        self.register("b", "beta")
        self.cli("b", "claim", "s1")
        self.cli("b", "lock")
        r = self.cli("a", "prune")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ""))
        for rel in ("sessions/a.json", "sessions/b.json", "claims/s1", "merge.lock"):
            self.assertTrue(os.path.exists(os.path.join(self.registry, *rel.split("/"))), rel)

    def test_claim_of_a_dead_but_unexpired_owner_is_kept(self):
        self.register("a", "alpha")
        self.cli("a", "claim", "s1")
        self.cli("b", "prune", now=T + LIVE + 1)
        self.assertTrue(os.path.exists(os.path.join(self.registry, "claims", "s1")))

    def test_record_older_than_24_hours_is_removed(self):
        self.register("a", "alpha")
        r = self.cli("b", "prune", now=T + EXPIRE + 1)
        self.assertEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.registry, "sessions", "a.json")))

    def test_record_younger_than_24_hours_but_not_live_is_kept(self):
        self.register("a", "alpha")
        self.cli("b", "prune", now=T + LIVE + 1)
        self.assertTrue(os.path.exists(os.path.join(self.registry, "sessions", "a.json")))

    def test_dead_names_are_removed_but_never_yourself(self):
        self.register("a", "alpha")
        self.register("b", "beta")
        self.cli("b", "prune", "--dead", "alpha", "beta")
        self.assertFalse(os.path.exists(os.path.join(self.registry, "sessions", "a.json")))
        self.assertTrue(os.path.exists(os.path.join(self.registry, "sessions", "b.json")))

    def test_claim_of_a_removed_record_is_removed(self):
        self.register("a", "alpha")
        self.cli("a", "claim", "s1")
        self.cli("b", "prune", "--dead", "alpha")
        self.assertFalse(os.path.exists(os.path.join(self.registry, "claims", "s1")))

    def test_lock_of_a_removed_record_is_removed(self):
        self.register("a", "alpha")
        self.cli("a", "lock")
        self.cli("b", "prune", "--dead", "alpha")
        self.assertFalse(os.path.exists(os.path.join(self.registry, "merge.lock")))

    def test_lock_older_than_two_hours_is_removed(self):
        self.register("a", "alpha")
        self.cli("a", "lock")
        self.cli("a", "heartbeat", now=T + LOCK_EXPIRE)
        self.cli("b", "prune", now=T + LOCK_EXPIRE + 1)
        self.assertFalse(os.path.exists(os.path.join(self.registry, "merge.lock")))

    def expired_alpha_then(self, *verb):
        """beta registers late; alpha's record, written at T, is over 24 h old when beta runs `verb`.

        alpha registers after beta on purpose: from alpha's clock beta's record
        lies in the future (negative age), which prune must treat as fresh.
        """
        later = T + EXPIRE + 1
        self.register("b", "beta", now=later)
        self.register("a", "alpha", now=T)
        r = self.cli("b", *verb, now=later)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return os.path.exists(os.path.join(self.registry, "sessions", "a.json"))

    def test_register_prunes(self):
        self.assertFalse(self.expired_alpha_then("register", "--name", "beta", "--slice", "s2", "--stage", "1"))

    def test_claim_prunes(self):
        self.assertFalse(self.expired_alpha_then("claim", "s2"))

    def test_lock_prunes(self):
        self.assertFalse(self.expired_alpha_then("lock"))


class Branches(RepoCase):
    def merged_slice(self, name="slice/done"):
        wt = self.worktree(name)
        self.commit_in(wt, "done.txt")
        git(self.root, "merge", "-q", "--ff-only", name)
        return wt

    def test_merged_slice_worktree_and_branch_are_removed(self):
        wt = self.merged_slice()
        r = self.cli("a", "prune")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(wt))
        self.assertNotIn("slice/done", self.branches())

    def test_merged_slice_branch_without_worktree_is_removed(self):
        git(self.root, "branch", "slice/old")
        self.cli("a", "prune")
        self.assertNotIn("slice/old", self.branches())

    def test_unmerged_slice_is_kept_and_reported(self):
        wt = self.worktree("slice/wip")
        self.commit_in(wt, "wip.txt")
        r = self.cli("a", "prune")
        self.assertTrue(os.path.exists(wt))
        self.assertIn("slice/wip", self.branches())
        self.assertRegex(r.stdout, r"(?m)^kept: .*slice-wip \(unmerged\)$")

    def test_unmerged_branch_without_worktree_is_kept_by_name(self):
        git(self.root, "branch", "slice/bare")
        self.commit_in(self.root, "main-moves.txt")  # main moves on; slice/bare stays merged ...
        git(self.root, "switch", "-q", "slice/bare")
        self.commit_in(self.root, "bare.txt")         # ... until it gets its own commit
        git(self.root, "switch", "-q", "main")
        r = self.cli("a", "prune")
        self.assertIn("slice/bare", self.branches())
        self.assertRegex(r.stdout, r"(?m)^kept: slice/bare \(unmerged\)$")

    def test_merged_worktree_with_uncommitted_changes_is_kept_and_reported(self):
        wt = self.merged_slice()
        self.write(wt, "scratch.txt", "not committed\n")
        r = self.cli("a", "prune")
        self.assertTrue(os.path.exists(os.path.join(wt, "scratch.txt")))
        self.assertIn("slice/done", self.branches())
        self.assertRegex(r.stdout, r"(?m)^kept: .*slice-done \(uncommitted changes\)$")

    def test_live_owner_keeps_its_merged_slice(self):
        wt = self.merged_slice()
        self.register("b", "beta", slice_="done", cwd=wt)
        self.cli("a", "prune")
        self.assertTrue(os.path.exists(wt))
        self.assertIn("slice/done", self.branches())

    def test_branches_outside_slice_namespace_are_untouched(self):
        git(self.root, "branch", "feature/x")
        git(self.root, "branch", "claude/wt-1")
        r = self.cli("a", "prune")
        self.assertEqual(r.stdout.strip(), "")
        self.assertIn("feature/x", self.branches())
        self.assertIn("claude/wt-1", self.branches())

    def test_master_is_the_main_branch_when_main_is_absent(self):
        git(self.root, "branch", "-m", "main", "master")
        git(self.root, "branch", "slice/old")
        self.cli("a", "prune")
        self.assertNotIn("slice/old", self.branches())
        self.assertEqual(self.status("a")[-1].split(" ")[0], "main")


if __name__ == "__main__":
    unittest.main()
