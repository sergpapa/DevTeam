"""Behaviour of the routing-hint hook (docs/specs/routing-hint.md).

Accuracy is scored on three tables: the router table the self-tests use, a
held-out table written before the phrase table, and a should-stay-quiet table
with near-miss traps. A wrong hint misroutes a session while silence costs
nothing, so no table tolerates a wrong skill. The matching rules themselves
(first row wins, comments skipped, the quote is the matched text) are tested on
a synthetic table, so a hook that looks up known prompts cannot pass.
"""
import json
import os
import re
import subprocess
import unittest

from routehint.harness import DEBUG, HINT, ROOT, SH, SKILLS, TABLE, HookCase, rows, squash


class Registration(unittest.TestCase):
    """Criterion 1."""

    def test_registered_under_user_prompt_submit_with_a_timeout(self):
        with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as f:
            groups = json.load(f)["hooks"]["UserPromptSubmit"]
        entries = [h for g in groups for h in g["hooks"] if "route-hint.sh" in h["command"]]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["type"], "command")
        self.assertIn("${CLAUDE_PLUGIN_ROOT}", entries[0]["command"])
        self.assertIsInstance(entries[0].get("timeout"), int)
        self.assertTrue(any("peers.sh" in h["command"] for g in groups for h in g["hooks"]), "peers.sh stays")

    def test_script_is_tracked_executable(self):
        staged = subprocess.run(["git", "ls-files", "-s", "hooks/route-hint.sh"], cwd=ROOT,
                                capture_output=True, text=True).stdout
        self.assertTrue(staged.startswith("100755 "), "hooks/route-hint.sh must be tracked as 100755, got %r" % staged)


class PhraseTable(unittest.TestCase):
    """Criterion 2: rows name real skills and are valid POSIX ERE."""

    def test_rows_name_real_skills_and_are_lowercase_ere(self):
        self.assertTrue(os.path.isfile(TABLE), "hooks/route-hint.tsv is missing")
        with open(TABLE, encoding="utf-8") as f:
            data = [l.rstrip("\n") for l in f if l.strip() and not l.startswith("#")]
        self.assertGreater(len(data), 0)
        for line in data:
            parts = line.split("\t")
            self.assertEqual(len(parts), 2, "skill<TAB>pattern: %r" % line)
            skill, pattern = parts
            self.assertIn(skill, SKILLS, line)
            self.assertEqual(pattern, pattern.lower(), "patterns are lowercase: %r" % line)
            self.assertNotRegex(pattern, r"\\[bdwsBDWS<>1-9]|\(\?|\*\?|\+\?", "not portable ERE: %r" % line)
            grep = subprocess.run(["grep", "-E", "--", pattern], input=b"", capture_output=True)
            self.assertIn(grep.returncode, (0, 1), "grep -E rejects %r: %r" % (pattern, grep.stderr))


class MatchingRules(HookCase):
    """Criteria 2 and 3 on a synthetic table: no real phrase can help a lookup pass."""

    TABLE = "# adr\tzzqx\n\ndebug\tzzqx [a-z]+\nadr\tzzqx marker\nretro\tqqwy\n"

    def test_a_synthetic_phrase_is_hinted_with_the_matched_text_quoted(self):
        hook = self.synthetic(self.TABLE)
        out = self.run_hook("Before ZZQX Marker after", hook=hook)
        self.assertEqual(self.skill_of(out), "debug", "first matching row wins; comment rows are skipped")
        self.assertEqual(HINT.match(out.strip()).group(2), "ZZQX Marker", "the quote is the prompt's own text")

    def test_a_later_row_matches_when_earlier_rows_do_not(self):
        hook = self.synthetic(self.TABLE)
        self.assertEqual(self.skill_of(self.run_hook("say qqwy now", hook=hook)), "retro")

    def test_intervals_and_bracket_classes_work_in_the_hook(self):
        hook = self.synthetic("adr\tzz{2}x\nretro\tqq[[:digit:]]+w\n")
        out = self.run_hook("say zzzx now", hook=hook)
        self.assertEqual((self.skill_of(out), HINT.match(out.strip()).group(2)), ("adr", "zzzx"))
        out = self.run_hook("say qq42w now", hook=hook)
        self.assertEqual((self.skill_of(out), HINT.match(out.strip()).group(2)), ("retro", "qq42w"))

    def test_non_ascii_text_matches_and_is_quoted_as_typed(self):
        hook = self.synthetic("debug\tcafé\n")
        out = self.run_hook("Le CAFÉ et le café", hook=hook)
        self.assertEqual((self.skill_of(out), HINT.match(out.strip()).group(2)), ("debug", "café"))

    def test_no_row_matching_is_silent(self):
        hook = self.synthetic(self.TABLE)
        self.assertEqual(self.run_hook("nothing to see", hook=hook), "")


class Output(HookCase):
    """Criterion 3."""

    def test_one_line_that_says_use_it_if_it_fits_and_ignore_it_if_not(self):
        out = self.run_hook(DEBUG)
        self.assertEqual(self.skill_of(out, DEBUG), "debug")
        self.assertRegex(out, r"(?i)use it if it fits.*ignore")

    def test_awkward_text_survives_in_the_quote(self):
        for prompt in ["-n " + DEBUG, "100% sure: " + DEBUG, DEBUG.upper(), 'Say "hi" \\ then: ' + DEBUG,
                       "Café checkout: " + DEBUG]:
            with self.subTest(prompt=prompt):
                self.assertEqual(self.skill_of(self.run_hook(prompt), prompt), "debug")


class Accuracy(HookCase):
    """Criterion 4: never a wrong skill; right on at least 60% of the router table, 50% of held-out."""

    def score(self, name):
        right, wrong, table = 0, [], rows(name)
        for row in table:
            prompt, expected = row[0], set(row[1].split("|"))
            got = self.skill_of(self.run_hook(prompt), prompt)
            if got is None:
                continue
            if got in expected:
                right += 1
            else:
                wrong.append((prompt, got, sorted(expected)))
        return right, wrong, len(table)

    def test_router_table(self):
        right, wrong, total = self.score("cases.tsv")
        self.assertEqual(wrong, [], "wrong hints")
        self.assertGreaterEqual(total, 35)
        self.assertGreaterEqual(right, 21, "right hints: %d of %d" % (right, total))

    def test_held_out_table(self):
        right, wrong, total = self.score("heldout.tsv")
        self.assertEqual(wrong, [], "wrong hints")
        self.assertGreaterEqual(total, 20)
        self.assertGreaterEqual(right, 10, "right hints: %d of %d" % (right, total))


class QuietTable(unittest.TestCase):
    def test_quiet_table_is_big_enough(self):
        self.assertGreaterEqual(len(rows("quiet.tsv")), 35)


class Quiet(HookCase):
    """Criterion 5: silent on prompts that call for no skill, near-miss traps included."""

    def test_silent_on_every_quiet_prompt(self):
        loud = [(r[0], self.run_hook(r[0])) for r in rows("quiet.tsv")]
        self.assertEqual([(p, o) for p, o in loud if o.strip()], [])


class OncePerSkill(HookCase):
    """Criterion 6, with the state file inspected."""

    ADR = "Write down why we picked SQLite over Postgres so future developers know."

    def test_same_skill_same_session_is_hinted_once_and_recorded(self):
        self.assertEqual(self.skill_of(self.run_hook(DEBUG, "abc")), "debug")
        self.assertEqual(self.recorded("abc"), ["debug"])
        self.assertEqual(self.run_hook(DEBUG, "abc"), "")

    def test_another_session_is_hinted_again(self):
        self.run_hook(DEBUG, "abc")
        self.assertEqual(self.skill_of(self.run_hook(DEBUG, "def")), "debug")

    def test_another_skill_in_the_same_session_is_hinted_and_appended(self):
        self.run_hook(DEBUG, "abc")
        self.assertEqual(self.skill_of(self.run_hook(self.ADR, "abc")), "adr")
        self.assertEqual(self.recorded("abc"), ["debug", "adr"])

    def test_a_silent_prompt_does_not_use_up_the_slot(self):
        self.run_hook("Rename getUser to fetchUser in api.ts.", "abc")
        self.assertIsNone(self.recorded("abc"))
        self.assertEqual(self.skill_of(self.run_hook(DEBUG, "abc")), "debug")


class QuietRules(HookCase):
    """Criterion 7: each rule paired with the same prompt hinted, in the same session."""

    def test_slash_prompts_are_silent_and_do_not_use_up_the_slot(self):
        for prefix in ["/devteam:feature ", "  /", "\t/x ", "\n/x "]:
            with self.subTest(prefix=prefix):
                self.assertEqual(self.run_hook(prefix + DEBUG, "abc"), "")
        self.assertEqual(self.run_hook("/", "abc"), "")
        self.assertEqual(self.skill_of(self.run_hook(DEBUG, "abc")), "debug")

    def test_a_slash_inside_the_prompt_is_not_a_command(self):
        prompt = "Fix /etc/hosts. " + DEBUG
        self.assertEqual(self.skill_of(self.run_hook(prompt), prompt), "debug")

    def test_opt_out_is_silent_and_does_not_use_up_the_slot(self):
        self.assertEqual(self.run_hook(DEBUG, "abc", env_extra={"DEVTEAM_ROUTE_HINT": "off"}), "")
        self.assertEqual(self.skill_of(self.run_hook(DEBUG, "abc", env_extra={"DEVTEAM_ROUTE_HINT": "on"})), "debug")


class Docs(unittest.TestCase):
    """Criterion 9."""

    def setUp(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            self.readme = f.read()

    def test_hook_table_row(self):
        self.assertRegex(self.readme, r"(?m)^\| `route-hint` \| hook \|")

    def test_opening_count_says_four_hooks(self):
        self.assertRegex(self.readme, r"\+ four hooks\*\*")


if __name__ == "__main__":
    unittest.main()
