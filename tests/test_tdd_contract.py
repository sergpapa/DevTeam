"""Pins the pre-PRE self-check in /tdd (retro of slice 14, 2026-12-03).

test-guardian PRE failed the first suite in all 5 slices of M1 so far, and
the gaps came in the same three kinds every time: a silent case a wrong
implementation passes, no race test for an atomic claim or lock, and no
hostile input. The self-check makes the author look for those three before
spending a guardian run. Each item is pinned as one sentence holding its parts.
"""
import unittest

from test_retro_contract import read, sections, section, sentence_with


class PrePreSelfCheck(unittest.TestCase):
    def setUp(self):
        self.text = read("skills", "tdd", "SKILL.md")
        self.check = section(sections(self.text), r"self-check")

    def test_section_exists_and_runs_before_test_guardian_pre(self):
        self.assertTrue(self.check, "/tdd needs a level-2 section named for the self-check")
        self.assertTrue(sentence_with(self.check, r"before", r"test-guardian", r"PRE"))

    def test_silent_cases_are_paired_with_an_asserting_case_on_the_same_setup(self):
        self.assertTrue(sentence_with(self.check, r"(silent|nothing|negative)", r"pair", r"same setup"))

    def test_atomic_claims_and_locks_get_a_race_test(self):
        self.assertTrue(sentence_with(self.check, r"(lock|claim|atomic)", r"(race|at once|concurren)"))

    def test_hostile_inputs_are_named(self):
        self.assertTrue(sentence_with(self.check, r"empty", r"garbage", r"quote", r"space", r"\.\."))


if __name__ == "__main__":
    unittest.main()
