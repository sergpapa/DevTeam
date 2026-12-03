"""Pins the prose-pin helpers themselves (retro of slice 5, 2026-12-03).

Prose pins passed reversed sentences in slice 3 (7 of 12 pin groups) and in
slice 5 (4 pins), because Pins.assertRule claimed to reject negated sentences
but never checked. These tests hold the helpers to that claim: assertRule
rejects a rule sentence reversed by a word outside code spans, and
assertProhibition is the one way to pin a rule that must say "never".
"""
import unittest

from test_retro_contract import Pins


class Helpers(unittest.TestCase):
    def setUp(self):
        self.pins = Pins("assertRule")

    def test_assert_rule_accepts_the_rule_as_stated(self):
        self.pins.assertRule("Build the loop before any hypothesis.", "loop", r"loop", r"hypothes")

    def test_assert_rule_rejects_the_reversed_rule(self):
        with self.assertRaises(AssertionError):
            self.pins.assertRule("Never build the loop before any hypothesis.", "loop", r"loop", r"hypothes")

    def test_assert_rule_rejects_do_not(self):
        with self.assertRaises(AssertionError):
            self.pins.assertRule("Do not write characterization tests first.", "char", r"characteri")

    def test_assert_rule_ignores_negation_inside_code_spans(self):
        self.pins.assertRule("An added suppression such as `pragma: no cover` is critical.", "supp",
                             r"suppression", r"critical")

    def test_assert_rule_still_fails_when_no_sentence_matches(self):
        with self.assertRaises(AssertionError):
            self.pins.assertRule("Something else entirely.", "loop", r"loop")

    def test_assert_prohibition_accepts_a_never_rule(self):
        self.pins.assertProhibition("Approved changes go in their own commit, never into the slice's.",
                                    "own commit", r"own commit")

    def test_assert_prohibition_rejects_the_same_rule_without_its_negation(self):
        with self.assertRaises(AssertionError):
            self.pins.assertProhibition("Approved changes go in their own commit.", "own commit", r"own commit")

    def test_assert_prohibition_ignores_negation_inside_code_spans(self):
        with self.assertRaises(AssertionError):
            self.pins.assertProhibition("Run `git diff --no-color` in its own commit.", "own commit", r"own commit")


if __name__ == "__main__":
    unittest.main()
