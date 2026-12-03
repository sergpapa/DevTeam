"""Pins the parallel-sessions protocol in the skill text (docs/specs/parallel-sessions.md B, D, E, F, G).

The scripts enforce claims and locks; the decisions around them (parallel or
advise against, when to message a peer, the merge order) live in prose. Each
rule is pinned as one sentence holding all its parts, the way
test_retro_contract.py does, so a sentence that names the words but drops the
rule fails. Orders are pinned by position: a merge that runs the suite after
fast-forwarding main is the bug, not a wording choice.
"""
import os
import re
import unittest

from test_retro_contract import read, sections, section, sentence_with, NEGATION

CLI_PATH = "${CLAUDE_SKILL_DIR}/../../hooks/devteam-session.sh"


def pos(text, pattern):
    m = re.search(pattern, text, re.I | re.S)
    return m.start() if m else -1


class FeatureStage0(unittest.TestCase):
    def setUp(self):
        self.stage0 = section(sections(read("skills", "feature", "SKILL.md")), r"^Stage 0 ")

    def test_peers_step_registers_then_reads_status_through_the_plugin_script(self):
        self.assertIn(CLI_PATH, self.stage0)
        self.assertNotEqual(pos(self.stage0, r"\bregister\b"), -1)
        self.assertLess(pos(self.stage0, r"\bregister\b"), pos(self.stage0, r"\bstatus\b"))

    def test_session_name_comes_from_list_agents(self):
        self.assertTrue(sentence_with(self.stage0, r"ListAgents", r"This session is", r"--name"))

    def test_no_peers_claims_and_continues(self):
        s = sentence_with(self.stage0, r"no peers", r"\bclaim\b")
        self.assertTrue(s, "no sentence ties `no peers` to claiming the slice")

    def test_a_live_peer_loads_the_protocol_file(self):
        self.assertTrue(sentence_with(self.stage0, r"peer", r"\$\{CLAUDE_SKILL_DIR\}/parallel\.md"))

    def test_peers_step_runs_before_the_acceptance_criteria(self):
        self.assertTrue(sentence_with(self.stage0, r"\bPeers\b", r"before", r"acceptance criteria"))
        self.assertLess(pos(self.stage0, r"\*\*Peers\*\*"), pos(self.stage0, r"Restate the request"))
        self.assertLess(pos(self.stage0, r"\bregister\b"), pos(self.stage0, r"parallel\.md"))

    def test_stage6_merges_through_the_protocol_when_a_peer_was_active(self):
        stage6 = section(sections(read("skills", "feature", "SKILL.md")), r"^Stage 6 ")
        self.assertTrue(sentence_with(stage6, r"peer", r"parallel\.md", r"merge"))


class Protocol(unittest.TestCase):
    def setUp(self):
        self.text = read("skills", "feature", "parallel.md")
        self.secs = sections(self.text)

    def sec(self, pattern):
        body = section(self.secs, pattern)
        self.assertTrue(body, "parallel.md needs a section matching %r" % pattern)
        return body

    def test_parallel_when_independent_claims_and_moves_to_a_worktree(self):
        d = self.sec(r"^Decide")
        s = sentence_with(d, r"\bParallel\b", r"independent", r"\bclaim\b", r"worktree", r"slice/<slug>")
        self.assertTrue(s)

    def test_advise_against_names_each_trigger_and_waits(self):
        d = self.sec(r"^Decide")
        s = sentence_with(d, r"Advise against", r"same slice", r"overlap", r"depend")
        self.assertTrue(s, "advise-against must name all three triggers in one rule")
        self.assertTrue(sentence_with(d, r"reason", r"(file|dependency)"))
        self.assertTrue(sentence_with(d, r"wait", r"user"))

    def test_override_stays_in_own_worktree(self):
        d = self.sec(r"^Decide")
        s = sentence_with(d, r"Override", r"own worktree")
        self.assertTrue(s)
        self.assertTrue(sentence_with(d, r"never", r"peer's worktree"))

    def test_messages_go_to_peers_at_three_moments_without_the_user_relaying(self):
        m = self.sec(r"^Messag")
        self.assertIn("SendMessage", m)
        moments = [(r"\bclaim", r"slice", r"files"), (r"after .*merg", r"rebase"), (r"before .*edit", r"path")]
        for parts in moments:
            self.assertTrue(sentence_with(m, *parts), parts)
        s = sentence_with(m, r"user", r"relay")
        self.assertTrue(s and re.search(NEGATION, s), "must say the user is not asked to relay")

    def test_merge_steps_run_in_order(self):
        m = self.sec(r"^Merge")
        order = [r"`lock`", r"rebase", r"full (test )?suite", r"Current state", r"--ff-only", r"`unlock`", r"SendMessage|message", r"`prune`"]
        places = [pos(m, p) for p in order]
        self.assertNotIn(-1, places, dict(zip(order, places)))
        self.assertEqual(places, sorted(places), dict(zip(order, places)))

    def test_main_checkout_branch_is_checked_before_the_fast_forward(self):
        m = self.sec(r"^Merge")
        self.assertNotEqual(pos(m, r"symbolic-ref"), -1)
        self.assertLess(pos(m, r"symbolic-ref"), pos(m, r"--ff-only"))
        self.assertTrue(sentence_with(m, r"symbolic-ref", r"main branch", r"stop"))

    def test_red_suite_releases_lock_and_never_merges(self):
        m = self.sec(r"^Merge")
        s = sentence_with(m, r"(fail|red)", r"unlock", r"stop")
        self.assertTrue(s)
        self.assertTrue(sentence_with(m, r"never", r"merge", r"(red|fail)"))

    def test_roadmap_untouched_until_the_lock(self):
        m = self.sec(r"^Merge")
        s = sentence_with(m, r"roadmap", r"(only|until|never)", r"lock")
        self.assertTrue(s)

    def test_late_peer_moves_to_a_worktree_before_the_next_edit(self):
        s = sentence_with(self.text, r"main checkout", r"peer", r"worktree", r"before .*edit")
        self.assertTrue(s)

    def test_prune_gets_the_names_missing_from_list_agents(self):
        s = sentence_with(self.text, r"prune", r"--dead", r"ListAgents")
        self.assertTrue(s)


class Hygiene(unittest.TestCase):
    def test_hygiene_runs_prune_and_reports_what_it_kept(self):
        text = read("skills", "hygiene", "SKILL.md")
        self.assertTrue(sentence_with(text, r"devteam-session\.sh prune", r"kept"))
        self.assertTrue(sentence_with(text, r"(registry|leftover|slice/\*)", r"(clean|empty|nothing)", r"one line"))


class Template(unittest.TestCase):
    def test_parallelism_rule_carves_out_sessions_the_user_opened(self):
        par = section(sections(read("CLAUDE.template.md")), r"^Parallelism")
        s = sentence_with(par, r"sessions? (that )?the user (opened|opens|started)", r"(coordinate|protocol|parallel\.md)")
        self.assertTrue(s, "the ~15x rule must say user-opened sessions coordinate instead of stopping")


if __name__ == "__main__":
    unittest.main()
