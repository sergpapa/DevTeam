"""Shared harness for the routing-hint tests (docs/specs/routing-hint.md).

The hook is driven the way Claude Code drives it: a JSON payload on stdin of
`sh hooks/route-hint.sh`. The state directory is redirected through
DEVTEAM_ROUTE_HINT_DIR so no test touches the real temp directory. A copy of
the hook can be run beside a synthetic phrase table, so the matching rules are
tested apart from the real table's phrases.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(ROOT, "hooks", "route-hint.sh")
TABLE = os.path.join(ROOT, "hooks", "route-hint.tsv")
SH = shutil.which("sh")
SKILLS = set(os.listdir(os.path.join(ROOT, "skills")))
HINT = re.compile(r'^DevTeam hint: .*/devteam:([a-z-]+)\b.*matched "(.+)"')
DEBUG = "The build broke and I cannot tell why."


def rows(name):
    """Non-comment rows of a tests/router table, split on tabs."""
    with open(os.path.join(ROOT, "tests", "router", name), encoding="utf-8") as f:
        return [l.rstrip("\n").split("\t") for l in f if l.strip() and not l.startswith("#")]


def squash(text):
    """Whitespace runs collapsed to one space, as the hook matches them."""
    return re.sub(r"\s+", " ", text).strip()


class HookCase(unittest.TestCase):
    hook = HOOK

    def setUp(self):
        self.assertTrue(SH, "sh must be on PATH (Git for Windows provides it)")
        self.assertTrue(os.path.isfile(self.hook), "hooks/route-hint.sh is missing")
        self.state = tempfile.mkdtemp(prefix="route-hint-")
        self.addCleanup(shutil.rmtree, self.state, True)
        self.statedir = os.path.join(self.state, "dir")
        self.n = 0

    def run_raw(self, stdin, env_extra=None, hook=None):
        env = dict(os.environ)
        env.pop("DEVTEAM_ROUTE_HINT", None)
        env["DEVTEAM_ROUTE_HINT_DIR"] = self.statedir
        env.update(env_extra or {})
        data = stdin if isinstance(stdin, bytes) else stdin.encode("utf-8")
        return subprocess.run([SH, hook or self.hook], input=data, capture_output=True, env=env, timeout=30)

    def payload(self, prompt, session=None, **extra):
        if session is None:
            self.n += 1
            session = "s%d" % self.n
        body = {"session_id": session, "transcript_path": "/tmp/t.jsonl", "cwd": ROOT,
                "hook_event_name": "UserPromptSubmit", "prompt": prompt}
        body.update(extra)
        return body

    def run_hook(self, prompt, session=None, env_extra=None, hook=None, dumps=None):
        """stdout of the hook for one prompt; each call gets a fresh session unless one is given.

        Default encoding is compact JSON with raw UTF-8, the shape Claude Code sends.
        """
        dumps = dumps or (lambda b: json.dumps(b, separators=(",", ":"), ensure_ascii=False))
        out = self.run_raw(dumps(self.payload(prompt, session)), env_extra, hook)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stderr, b"", "the hook writes nothing to stderr")
        return out.stdout.decode("utf-8")

    def skill_of(self, stdout, prompt=None):
        """The skill a hint names, or None when silent. With `prompt`, the quote must be text from it."""
        if not stdout.strip():
            return None
        lines = stdout.strip("\n").split("\n")
        self.assertEqual(len(lines), 1, "exactly one line: %r" % stdout)
        m = HINT.match(lines[0])
        self.assertIsNotNone(m, "hint line has the wrong shape: %r" % lines[0])
        if prompt is not None:
            self.assertIn(m.group(2).lower(), squash(prompt).lower(), "the quote is text from the prompt")
        return m.group(1)

    def recorded(self, session):
        path = os.path.join(self.statedir, session)
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            return [l.strip() for l in f if l.strip()]

    def synthetic(self, table_text):
        """A copy of the hook beside a synthetic route-hint.tsv; returns the copied hook's path."""
        d = os.path.join(self.state, "hooks")
        os.makedirs(d, exist_ok=True)
        shutil.copy(self.hook, os.path.join(d, "route-hint.sh"))
        with open(os.path.join(d, "route-hint.tsv"), "w", encoding="utf-8", newline="\n") as f:
            f.write(table_text)
        return os.path.join(d, "route-hint.sh")
