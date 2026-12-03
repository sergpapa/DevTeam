"""Pins the slice 5 skill content (docs/specs/skill-content.md).

Most of this slice is prose, so most pins hold one rule sentence with all its
parts, as in test_retro_contract. Two pieces are checkable as behaviour: the
rationalization tables are parsed as tables, and the Stage 5 marker grep is
extracted from /feature and run against a scratch git repo, so a command that
misses a marker, or fires on Markdown, a diff header, or a context line, fails.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from test_retro_contract import Pins, read, sections, section, section_index, sentence_with

SH = shutil.which("sh")
# Words that reverse a rule. Narrower than NEGATION, so a rule that must say
# "no tests" or "not by reading" can still be guarded against "never" and "don't".
HARD_NEGATION = r"(?i)\b(never|don't|do not|doesn't|does not|shouldn't|should not|acceptable|ignore these)\b"


def table(body):
    """(header, rows) of the first Markdown table in body, or (None, [])."""
    lines = []
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|"):
            lines.append([c.strip() for c in s.strip("|").split("|")])
        elif lines:
            break
    if len(lines) < 2 or not all(re.fullmatch(r":?-{3,}:?", c) for c in lines[1]):
        return None, []
    return lines[0], lines[2:]


def distinct_rows(patterns, excuses):
    """True if each pattern can be matched to a different excuse (small backtracking match)."""
    patterns = list(patterns)

    def assign(i, used):
        if i == len(patterns):
            return True
        for j, e in enumerate(excuses):
            if j not in used and re.search(patterns[i], e, re.I) and assign(i + 1, used | {j}):
                return True
        return False

    return assign(0, frozenset())


def prose(sentence):
    """The sentence with code spans removed, so a marker like `pragma: no cover` is not read as a negation."""
    return re.sub(r"`[^`]*`", "", sentence)


class Rules(Pins):
    def assertFirmRule(self, text, why, *patterns):
        """A sentence holds every pattern and has no reversing word outside code spans."""
        found = self.assertRule(text, why, *patterns)
        self.assertNotRegex(prose(found), HARD_NEGATION, why + " (the rule sentence is reversed)")
        return found


class DiscoverTerms(Rules):
    """Criterion 1: the brief template has Terms, and later stages name things with them."""

    def setUp(self):
        self.text = read("skills", "discover", "SKILL.md")
        self.stage3 = section(sections(self.text), r"Stage 3")

    def template(self):
        fence = re.search(r"^```markdown\n(.*?)^```", self.text, re.M | re.S)
        self.assertIsNotNone(fence, "/discover lost its brief template")
        return fence.group(1)

    def test_template_has_a_terms_section(self):
        self.assertRegex(self.template(), r"(?m)^## Terms\s*$")

    def test_one_line_per_term_carries_meaning_and_synonyms_to_avoid(self):
        body = re.search(r"(?ms)^## Terms\s*$(.*?)(?=^## |\Z)", self.template())
        self.assertIsNotNone(body)
        lines = [l for l in body.group(1).splitlines() if re.search(r"(?i)meaning", l)]
        self.assertTrue(any(re.search(r"(?i)(synonym|alias|avoid)", l) for l in lines),
                        "one Terms line must hold the meaning and the synonyms to avoid")

    def test_later_stages_name_things_with_the_terms(self):
        self.assertPositiveRule(self.stage3, "Stage 3 must say later stages use the Terms",
                                r"\bTerms\b", r"(later stages|/feature)", r"\b(name|use)")


class AdoptTerms(Rules):
    """Criterion 2: /adopt rebuilds Terms from identifiers and the interview."""

    def setUp(self):
        self.stage3 = section(sections(read("skills", "adopt", "SKILL.md")), r"Stage 3")

    def test_terms_come_from_identifiers_and_interview(self):
        self.assertPositiveRule(self.stage3, "Terms must be reconstructed from code and owner",
                                r"\bTerms\b", r"identifier", r"(interview|owner)")

    def test_mismatched_words_are_flagged(self):
        self.assertPositiveRule(self.stage3, "a code/owner word mismatch must be flagged",
                                r"different words?", r"flag")


class FeatureStage0(Rules):
    """Criteria 3 and 4: Stage 0 uses Terms and names the slice's test seam."""

    def setUp(self):
        self.stage0 = section(sections(read("skills", "feature", "SKILL.md")), r"^Stage 0\b")

    def test_criteria_and_test_names_use_brief_terms(self):
        self.assertPositiveRule(self.stage0, "criteria and test names must use the brief's Terms",
                                r"\bTerms\b", r"brief\.md", r"criteria", r"test names")

    def test_new_terms_are_appended_to_the_brief(self):
        self.assertPositiveRule(self.stage0, "a new domain term must be appended to Terms",
                                r"new", r"term", r"(append|add)", r"\bTerms\b")

    def test_spec_names_the_test_seam(self):
        self.assertPositiveRule(self.stage0, "the spec must name the slice's test seam",
                                r"\bseam\b", r"spec", r"\bnames?\b")

    def test_default_seam_is_the_outermost_in_process_one(self):
        self.assertPositiveRule(self.stage0, "default seam: outermost a real caller uses, in-process",
                                r"default", r"outermost", r"caller", r"in-process")

    def test_network_or_browser_seam_falls_back_with_an_end_to_end_check(self):
        self.assertPositiveRule(self.stage0, "network/browser seam: nearest in-process + one e2e check",
                                r"(network|browser)", r"nearest", r"end-to-end", r"Stage 4")


class DebugLoop(Rules):
    """Criterion 5: /debug is built around a failing loop."""

    def setUp(self):
        self.secs = sections(read("skills", "debug", "SKILL.md"))
        self.phase1 = section(self.secs, r"^Phase 1\b")
        self.phase4 = section(self.secs, r"^Phase 4\b")

    def test_phase_1_is_headed_for_the_loop(self):
        i = section_index(self.secs, r"^Phase 1\b")
        self.assertIsNotNone(i)
        self.assertRegex(self.secs[i][0], r"(?i)loop")

    def test_one_fast_command_that_fails_while_the_bug_is_present(self):
        self.assertPositiveRule(self.phase1, "the loop is one command, seconds long, failing on the bug",
                                r"one command", r"seconds", r"fails? while the bug is present")

    def test_the_loop_comes_before_any_hypothesis(self):
        self.assertFirmRule(self.phase1, "build the loop before any hypothesis",
                            r"loop.*\bbefore\b.*hypothes")

    def test_hypotheses_are_tested_by_running_the_loop_not_reading_code(self):
        self.assertFirmRule(self.phase1, "hypotheses are tested by running the loop",
                            r"hypothes", r"running (the|that) loop.*\bnot\b.*reading")

    def test_intermittent_bugs_get_a_failure_count(self):
        self.assertPositiveRule(self.phase1, "an intermittent bug runs the loop many times and counts",
                                r"intermittent", r"(many|\d+) (times|runs)", r"count")

    def test_phase_4_turns_the_loop_into_the_regression_test(self):
        self.assertPositiveRule(self.phase4, "the loop becomes the regression test",
                                r"loop", r"regression test")


class DebugLayerTrap(Rules):
    """Criterion 6: the override-layer trap is named in Phase 2."""

    def setUp(self):
        self.phase2 = section(sections(read("skills", "debug", "SKILL.md")), r"^Phase 2\b")

    def test_trap_is_named(self):
        self.assertRegex(self.phase2, r"(?i)layer-ordering trap")

    def test_a_fix_with_no_effect_sends_you_to_the_layer_that_wins(self):
        self.assertFirmRule(self.phase2, "no-effect fix: stop editing it, find the layer before/after that wins",
                            r"(no effect|changes nothing|nothing changes)", r"stop editing",
                            r"(before|after)", r"(wins|overrid)")

    def test_examples_are_named(self):
        self.assertPositiveRule(self.phase2, "examples: middleware, precedence, cascade, cache",
                                r"middleware", r"precedence", r"cascade", r"cache")


class RationalizationTables(Rules):
    """Criterion 7: two-column excuse/reality tables, at least 5 rows, required rows on distinct rows."""

    TDD = {
        "too simple to test": r"(too simple|trivial)",
        "tests after the code": r"\b(after|later)\b",
        "adjusting a wrong-looking test": r"(adjust|tweak|loosen|test is wrong)",
        "a test that already passes": r"already pass",
        "mocking to go faster": r"\bmock",
    }
    DEBUG = {
        "fixing a seen bug without a repro": r"(I can see|obvious)",
        "a guard or retry when it won't reproduce": r"\b(guard|retry)\b",
        "one passing run of an intermittent bug": r"(once|one run|one green)",
        "a longer timeout": r"timeout",
        "while-I'm-here fixes": r"while I'm here",
    }
    ENDORSE = r"(?i)^(fine|ok|okay|true|sure|yes|agreed|right|correct)\b"

    def check(self, path, required):
        body = section(sections(read(*path)), r"^Rationali[sz]ations$")
        self.assertTrue(body, "%s needs a '## Rationalizations' section" % "/".join(path))
        header, rows = table(body)
        self.assertIsNotNone(header, "the section must hold a Markdown table")
        self.assertEqual(len(header), 2, "the table has exactly two columns")
        self.assertRegex(header[0], r"(?i)excuse")
        self.assertRegex(header[1], r"(?i)reality")
        self.assertGreaterEqual(len(rows), 5)
        for row in rows:
            self.assertEqual(len(row), 2, "row %r" % row)
            self.assertTrue(row[0] and len(row[1]) > 20, "row %r needs an excuse and a real answer" % row)
            self.assertNotRegex(row[1], self.ENDORSE, "the reality cell must not endorse the excuse: %r" % row)
        excuses = [r[0] for r in rows]
        for name, pattern in required.items():
            self.assertTrue(any(re.search(pattern, e, re.I) for e in excuses), "missing row: " + name)
        self.assertTrue(distinct_rows(required.values(), excuses),
                        "each required excuse needs its own row, not one row naming several")

    def test_tdd_table(self):
        self.check(("skills", "tdd", "SKILL.md"), self.TDD)

    def test_debug_table(self):
        self.check(("skills", "debug", "SKILL.md"), self.DEBUG)

    def test_table_parser_rejects_a_list(self):
        self.assertEqual(table("- excuse: reality\n- a: b\n"), (None, []))

    def test_distinct_rows_rejects_one_row_naming_everything(self):
        rows = ["too simple, adjust it, after, already passes, mock it", "x", "y", "z", "w"]
        self.assertFalse(distinct_rows(self.TDD.values(), rows))


class TddCharacterization(Rules):
    """Criterion 8: characterization first, proved by sabotage."""

    def setUp(self):
        self.char = section(sections(read("skills", "tdd", "SKILL.md")), r"characteri[sz]")

    def test_section_exists(self):
        self.assertTrue(self.char, "/tdd needs a level-2 section on characterization")

    def test_characterize_before_changing_untested_code(self):
        self.assertFirmRule(self.char, "characterize untested code before changing it",
                            r"before.*(no tests|untested|without tests)", r"characteri[sz]")

    def test_at_the_outermost_cheap_seam(self):
        self.assertPositiveRule(self.char, "characterize at the outermost cheap seam",
                                r"outermost seam", r"cheap")

    def test_wrong_looking_behavior_is_pinned_and_recorded_not_fixed(self):
        found = self.assertRule(self.char, "wrong-looking behavior is pinned as is",
                                r"looks wrong", r"pinned", r"record")
        self.assertRegex(found, r"(?i)(not fixed|instead of fix|never fix|don't fix|do not fix)")

    def test_sabotage_check_replaces_seen_to_fail(self):
        self.assertFirmRule(self.char, "sabotage: break the behavior, see it fail, revert",
                            r"sabotage", r"fail", r"revert")

    def test_first_run_green_is_why_sabotage_exists(self):
        self.assertFirmRule(self.char, "they pass on first run, so the red rule's proof is sabotage",
                            r"first run", r"red rule", r"sabotage")

    def test_changing_a_pinned_behavior_is_its_own_approved_step(self):
        self.assertPositiveRule(self.char, "changing a pinned behavior needs its own approved step",
                                r"pinned", r"own step", r"approv")


class AdoptCharacterization(Rules):
    """Criterion 9: /adopt's Milestone 0 follows /tdd's strategy."""

    def test_milestone_0_points_at_tdd_characterization_with_sabotage(self):
        stage3 = section(sections(read("skills", "adopt", "SKILL.md")), r"Stage 3")
        self.assertPositiveRule(stage3, "Milestone 0 follows /tdd characterization-first, sabotage included",
                                r"characteri[sz]", r"/tdd", r"sabotage")


class GuardianPost(Rules):
    """Criterion 10: POST audits the whole slice for suppressions, skips, deleted tests."""

    SUPPRESSIONS = ["@ts-ignore", "@ts-expect-error", "eslint-disable", "# noqa", "# type: ignore",
                    "pragma: no cover", "istanbul ignore"]
    SKIPS = [".skip(", "xit(", "@pytest.mark.skip", "xfail", "unittest.skip", "@Disabled", "t.Skip"]

    def setUp(self):
        self.post = section(sections(read("agents", "test-guardian.md")), r"^POST mode")

    def assertFirmRule(self, text, why, *patterns):
        found = super().assertFirmRule(text, why, *patterns)
        self.assertNotRegex(prose(found), r"(?i)(\bnot|\bnon-?|\bun-?)critical|\bnot\b[^.]*critical",
                            why + " (the sentence says it is not critical)")
        return found

    def test_diffs_the_whole_slice_from_the_red_commit(self):
        self.assertPositiveRule(self.post, "POST diffs the whole slice from the red commit",
                                r"whole slice", r"red commit")

    def test_added_suppressions_are_critical_and_listed_in_the_rule(self):
        found = self.assertFirmRule(self.post, "an added suppression is critical",
                                    r"added suppression", r"critical")
        for marker in self.SUPPRESSIONS:
            self.assertIn(marker, found, "the suppression rule must list " + marker)

    def test_added_skips_are_critical_and_listed_in_the_rule(self):
        found = self.assertFirmRule(self.post, "an added skip is critical",
                                    r"added skip", r"critical")
        for marker in self.SKIPS:
            self.assertIn(marker, found, "the skip rule must list " + marker)

    def test_deleted_test_files_are_critical(self):
        self.assertFirmRule(self.post, "a deleted test file is critical",
                            r"deleted test files?", r"critical")

    def test_a_lower_test_count_than_red_is_critical(self):
        self.assertFirmRule(self.post, "a lower collected-test count than at red is critical",
                            r"(collected|test count)", r"(lower|fewer|drop)", r"red commit", r"critical")

    def test_downgrade_only_with_spec_or_recorded_approval(self):
        self.assertFirmRule(self.post, "downgrade only when the spec or a recorded approval covers it",
                            r"downgrad", r"only (when|if)", r"spec", r"approv")


class Stage5MarkerGrep(Rules):
    """Criterion 11: Stage 5 runs POST on a marker hit; the command is run for real.

    Contract for the command: it prints the matching added lines, so empty output
    means no hit. Every scratch repo sets color.ui=always and diff.noprefix=true,
    so a command that relies on the user's diff defaults fails here.
    """

    LINES = {
        "@ts-ignore": "// @ts-ignore",
        "@ts-expect-error": "// @ts-expect-error wrong type",
        "eslint-disable": "// eslint-disable-next-line no-console",
        "# noqa": "x = 1  # noqa: E501",
        "# type: ignore": "y = f()  # type: ignore[arg-type]",
        "pragma: no cover": "if debug:  # pragma: no cover",
        "istanbul ignore": "/* istanbul ignore next */",
        ".skip(": 'it.skip("totals", () => {})',
        "xit(": 'xit("totals", () => {})',
        "@pytest.mark.skip": '@pytest.mark.skip(reason="later")',
        "xfail": "@pytest.mark.xfail",
        "unittest.skip": '@unittest.skip("later")',
        "@Disabled": "@Disabled",
        "t.Skip": 't.Skip("later")',
    }
    CLEAN = "def mean(xs):\n    return sum(xs) / len(xs)"

    def setUp(self):
        self.stage5 = section(sections(read("skills", "feature", "SKILL.md")), r"^Stage 5\b")

    def command(self):
        found = re.search(r"`(git diff[^`]*grep[^`]*)`", self.stage5)
        self.assertIsNotNone(found, "Stage 5 must give the marker grep as one code span")
        cmd = found.group(1)
        self.assertIn("<red-commit>", cmd)
        return cmd

    def test_post_runs_when_test_files_changed_or_on_a_marker_hit(self):
        self.assertFirmRule(self.stage5, "POST runs when test files changed, or on a marker hit",
                            r"POST", r"test files (changed|moved)", r"\bor\b", r"marker")

    def run_case(self, files, before=None, after=None):
        """Commit a red baseline, add `files` (path -> text), optionally rewrite base.py, run the command."""
        self.assertTrue(SH, "sh must be on PATH to run the Stage 5 command")
        cmd = self.command()
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo, True)

        def git(*a):
            return subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True, text=True)

        git("init", "-q")
        for key, value in [("user.email", "t@example.test"), ("user.name", "t"),
                           ("commit.gpgsign", "false"), ("color.ui", "always"), ("diff.noprefix", "true")]:
            git("config", key, value)
        base = os.path.join(repo, "base.py")
        with open(base, "w", encoding="utf-8") as f:
            f.write(before if before is not None else "def total(xs):\n    return sum(xs)\n")
        git("add", "-A")
        git("commit", "-qm", "red")
        red = git("rev-parse", "HEAD").stdout.strip()
        if after is not None:
            with open(base, "w", encoding="utf-8") as f:
                f.write(after)
        for path, text in files.items():
            full = os.path.join(repo, path)
            os.makedirs(os.path.dirname(full) or repo, exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        git("add", "-A")
        git("commit", "-qm", "green")
        out = subprocess.run([SH, "-c", cmd.replace("<red-commit>", red)], cwd=repo,
                             capture_output=True, text=True)
        return out.stdout.strip()

    def test_each_marker_in_an_added_code_line_is_a_hit(self):
        for marker, line in self.LINES.items():
            with self.subTest(marker=marker):
                self.assertTrue(self.run_case({"src/app.js": line}), "missed " + marker)

    def test_marker_on_an_added_line_starting_with_plus_plus_is_a_hit(self):
        self.assertTrue(self.run_case({"src/app.js": "++count;  // @ts-ignore"}))

    def test_clean_added_code_is_no_hit(self):
        self.assertEqual(self.run_case({"src/app.py": self.CLEAN}), "")

    def test_exit_calls_are_no_hit(self):
        self.assertEqual(self.run_case({"src/cli.py": "import sys\nsys.exit(1)",
                                        "src/cli.js": "process.exit(1)"}), "")

    def test_marker_in_a_file_name_is_no_hit(self):
        self.assertEqual(self.run_case({"tests/xfail_helpers.py": self.CLEAN, "src/noqa.py": self.CLEAN}), "")

    def test_marker_on_an_unchanged_context_line_is_no_hit(self):
        before = "import os  # noqa\n\ndef total(xs):\n    return sum(xs)\n"
        after = "import os  # noqa\n\ndef total(xs):\n    return sum(xs) + 0\n"
        self.assertEqual(self.run_case({}, before=before, after=after), "")

    def test_removed_marker_is_no_hit(self):
        self.assertEqual(self.run_case({}, before="import os  # noqa\nx = 1\n", after="x = 1\n"), "")

    def test_removed_marker_paired_with_the_same_marker_added_is_a_hit(self):
        self.assertTrue(self.run_case({}, before="import os  # noqa\nx = 1\n", after="x = 1  # noqa\n"))

    def test_marker_in_markdown_anywhere_is_no_hit(self):
        md = "Never add `# noqa` or `.skip(` to pass."
        self.assertEqual(self.run_case({"README.md": md, "skills/x/SKILL.md": md,
                                        "docs/my notes.md": md}), "")

    def test_marker_in_markdown_with_a_clean_code_change_is_no_hit(self):
        self.assertEqual(self.run_case({"docs/notes.md": "Never add `# noqa`.", "src/a.py": self.CLEAN}), "")

    def test_marker_in_a_path_with_a_space_is_a_hit(self):
        self.assertTrue(self.run_case({"src/my file.py": "x = 1  # noqa"}))


class ReviewFixes(Rules):
    """/code-review findings on slice 5 (docs/specs/skill-content.md, slice record)."""

    def setUp(self):
        self.feature = sections(read("skills", "feature", "SKILL.md"))

    def test_stage_3_ends_with_a_green_commit_before_review(self):
        stage3 = section(self.feature, r"^Stage 3\b")
        self.assertFirmRule(stage3, "Stage 3 commits the green implementation so Stage 5 can diff it",
                            r"commit", r"green", r"Stage 5")

    def test_stage_2_records_the_collected_test_count(self):
        stage2 = section(self.feature, r"^Stage 2\b")
        self.assertFirmRule(stage2, "Stage 2 records the collected-test count for POST",
                            r"(collected|test count)", r"(slice record|commit message)")

    def test_a_brief_without_terms_gets_the_section(self):
        stage0 = section(self.feature, r"^Stage 0\b")
        self.assertFirmRule(stage0, "a brief without Terms gets a Terms section in /discover's format",
                            r"(lacks|has no|without)", r"\bTerms\b", r"(add|create)", r"/discover")

    def test_intermittent_regression_test_pins_the_deterministic_cause(self):
        phase4 = section(sections(read("skills", "debug", "SKILL.md")), r"^Phase 4\b")
        self.assertFirmRule(phase4, "an intermittent bug's regression test pins the deterministic cause",
                            r"intermittent", r"deterministic", r"(stress|50)")

    def test_guardian_lists_focus_markers_as_skips(self):
        post = section(sections(read("agents", "test-guardian.md")), r"^POST mode")
        found = self.assertRule(post, "the skip rule lists focus markers", r"added skip", r"critical")
        for marker in [".only(", "fit(", "fdescribe("]:
            self.assertIn(marker, found)


class FocusMarkers(Stage5MarkerGrep):
    """A focus marker runs one test and drops the rest, so it is a skip."""

    LINES = {".only(": 'describe.only("totals", () => {})',
             "fit(": 'fit("totals", () => {})',
             "fdescribe(": 'fdescribe("totals", () => {})'}

    def test_profit_and_benefit_calls_are_no_hit(self):
        self.assertEqual(self.run_case({"src/a.py": "x = profit(1)\ny = benefit(2)"}), "")


class Docs(Rules):
    """Criterion 13: README rows and the review-depth bullet."""

    def setUp(self):
        self.readme = read("README.md")

    def row(self, name):
        found = re.search(r"(?m)^\| `%s` \|.*$" % re.escape(name), self.readme)
        self.assertIsNotNone(found, "README lost the %s row" % name)
        return found.group(0)

    def test_debug_row_names_the_loop(self):
        self.assertRegex(self.row("/debug"), r"(?i)loop")

    def test_tdd_row_names_characterization(self):
        self.assertRegex(self.row("/tdd"), r"(?i)characteri[sz]")

    def test_discover_row_names_terms(self):
        self.assertRegex(self.row("/discover"), r"\bTerms\b")

    def test_guardian_row_names_suppressions(self):
        self.assertRegex(self.row("test-guardian"), r"(?i)suppression")

    def test_review_depth_bullet_names_the_marker_trigger(self):
        bullet = re.search(r"(?m)^- Review depth scales.*$", self.readme)
        self.assertIsNotNone(bullet)
        self.assertRegex(bullet.group(0), r"(?i)(marker|suppression)")


if __name__ == "__main__":
    unittest.main()
