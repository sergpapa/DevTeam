"""Runs the Stage 5 marker grep from /feature for real (docs/specs/skill-content.md, criterion 11).

The command is extracted from the skill text and run with sh in a scratch git
repo, so a command that misses a marker, or fires on Markdown, a diff header,
or a context line, fails here. Split from test_skill_content_contract.py, which
holds the prose pins.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from test_retro_contract import read, sections, section
from test_skill_content_contract import Rules

SH = shutil.which("sh")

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


class FocusMarkers(Stage5MarkerGrep):
    """A focus marker runs one test and drops the rest, so it is a skip."""

    LINES = {".only(": 'describe.only("totals", () => {})',
             "fit(": 'fit("totals", () => {})',
             "fdescribe(": 'fdescribe("totals", () => {})'}

    def test_profit_and_benefit_calls_are_no_hit(self):
        self.assertEqual(self.run_case({"src/a.py": "x = profit(1)\ny = benefit(2)"}), "")


if __name__ == "__main__":
    unittest.main()
