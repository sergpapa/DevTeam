"""Regression tests for the slice-14 /code-review findings (docs/specs/parallel-sessions.md).

Each test reproduces one reviewed defect: a prune that deletes an open
session's worktree, a claim stolen while a record is being rewritten, a
crashed claim nobody can ever take, a regex branch lookup, and records that
outlive their session. Written red before the fixes.
"""
import os
import time
import unittest

from peers.harness import RepoCase, T, LIVE, git


class PruneKeepsOpenSessionsWorktrees(RepoCase):
    def merged_slice(self, name):
        wt = self.worktree(name)
        self.commit_in(wt, name.replace("/", "-") + ".txt")
        git(self.root, "merge", "-q", "--ff-only", name)
        return wt

    def test_idle_but_unexpired_owner_keeps_its_merged_slice(self):
        wt = self.merged_slice("slice/done")
        self.register("b", "beta", slice_="done", cwd=wt)
        self.cli("a", "prune", now=T + LIVE + 600)  # beta idle 40 min, session still open
        self.assertTrue(os.path.exists(wt))
        self.assertIn("slice/done", self.branches())

    def test_claimed_slug_protects_a_renamed_fresh_branch(self):
        self.register("b", "beta", slice_="s2")
        self.assertEqual(self.cli("b", "claim", "s2").returncode, 0)
        wt = self.worktree("worktree-tmp")
        git(wt, "branch", "-m", "slice/s2")  # the rename parallel.md prescribes: reflog now has 2 entries
        self.cli("a", "prune")
        self.assertTrue(os.path.exists(wt))
        self.assertIn("slice/s2", self.branches())


class ClaimsSurviveRecordRewrites(RepoCase):
    def test_owner_record_present_but_unreadable_still_holds(self):
        self.register("a", "alpha")
        self.register("b", "beta")
        self.cli("a", "claim", "s1")
        open(os.path.join(self.registry, "sessions", "a.json"), "w").close()  # mid-rewrite: truncated
        r = self.cli("b", "claim", "s1")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_hook_heartbeat_rewrite_leaves_no_temp_files(self):
        self.register("a", "alpha")
        self.hook("UserPromptSubmit", "a", self.root, now=T + 1000)
        self.assertEqual(sorted(os.listdir(os.path.join(self.registry, "sessions"))), ["a.json"])
        self.assertEqual(self.record("a")["heartbeat"], T + 1000)


class OwnerlessLeftovers(RepoCase):
    def ownerless(self, rel, age_s):
        path = os.path.join(self.registry, *rel.split("/"))
        os.makedirs(path)
        old = time.time() - age_s
        os.utime(path, (old, old))
        return path

    def test_ownerless_claim_or_lock_older_than_two_minutes_is_pruned(self):
        self.register("a", "alpha")
        claim = self.ownerless("claims/s1", 600)
        lock = self.ownerless("merge.lock", 600)
        self.cli("a", "prune")
        self.assertFalse(os.path.exists(claim))
        self.assertFalse(os.path.exists(lock))
        self.assertEqual(self.cli("a", "claim", "s1").returncode, 0)

    def test_fresh_ownerless_claim_is_a_racer_mid_write_and_stays(self):
        self.register("a", "alpha")
        claim = self.ownerless("claims/s1", 0)
        self.cli("a", "prune")
        self.assertTrue(os.path.exists(claim))


class BranchLookupIsExact(RepoCase):
    def test_dot_in_branch_name_does_not_match_another_branch(self):
        git(self.root, "branch", "slice/a.b")
        git(self.root, "switch", "-q", "slice/a.b")
        self.commit_in(self.root, "ab.txt")
        git(self.root, "switch", "-q", "main")
        wt = self.worktree("slice/aXb")
        self.commit_in(wt, "axb.txt")
        r = self.cli("a", "prune")
        self.assertRegex(r.stdout, r"(?m)^kept: slice/a\.b \(unmerged\)$")


class SessionEnd(RepoCase):
    def test_session_end_removes_own_record_claims_and_lock_only(self):
        self.register("a", "alpha")
        self.register("b", "beta")
        self.cli("a", "claim", "s1")
        self.cli("b", "claim", "s2")
        self.cli("a", "lock")
        self.assertEqual(self.hook("SessionEnd", "a", self.root), "")
        reg = self.registry
        self.assertFalse(os.path.exists(os.path.join(reg, "sessions", "a.json")))
        self.assertFalse(os.path.exists(os.path.join(reg, "claims", "s1")))
        self.assertFalse(os.path.exists(os.path.join(reg, "merge.lock")))
        self.assertTrue(os.path.exists(os.path.join(reg, "sessions", "b.json")))
        self.assertTrue(os.path.exists(os.path.join(reg, "claims", "s2")))

    def test_session_end_leaves_another_holders_lock(self):
        self.register("a", "alpha")
        self.register("b", "beta")
        self.cli("b", "lock")
        self.hook("SessionEnd", "a", self.root)
        self.assertTrue(os.path.exists(os.path.join(self.registry, "merge.lock")))

    def test_session_end_is_registered(self):
        import json
        from peers.harness import ROOT
        with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as f:
            hooks = json.load(f)["hooks"]
        cmds = [h["command"] for e in hooks.get("SessionEnd", []) for h in e["hooks"]]
        self.assertIn('"${CLAUDE_PLUGIN_ROOT}"/hooks/peers.sh', cmds)


if __name__ == "__main__":
    unittest.main()
