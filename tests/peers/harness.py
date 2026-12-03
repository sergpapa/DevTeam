"""Shared harness for the parallel-sessions tests (docs/specs/parallel-sessions.md).

Why real git repositories: the registry lives in the git common dir that every
worktree of a clone shares, and prune removes real worktrees and branches. A
mock would prove nothing about either. Time is injected through DEVTEAM_NOW so
liveness (30 min), record expiry (24 h) and lock expiry (2 h) are tested
without sleeping.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLI = os.path.join(ROOT, "hooks", "devteam-session.sh")
HOOK = os.path.join(ROOT, "hooks", "peers.sh")
SH = shutil.which("sh")
if SH is None:
    raise RuntimeError("parallel-sessions tests need `sh` on PATH (Git for Windows provides it)")

T = 1_800_000_000  # a fixed "now"; tests add offsets to it
LIVE = 1800
EXPIRE = 86400
LOCK_EXPIRE = 7200
ASK_PREFIX = '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"'


def fwd(path):
    """The record's path form: absolute, `/` separators."""
    return path.replace("\\", "/")


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def clean_env():
    env = dict(os.environ)
    for key in ("DEVTEAM_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "DEVTEAM_NOW"):
        env.pop(key, None)
    return env


class RepoCase(unittest.TestCase):
    """A fresh repo on `main` with one commit, per test."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="peers-"))
        self.root = os.path.join(self.tmp, "repo")
        os.makedirs(self.root)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")
        git(self.root, "config", "core.autocrlf", "false")
        self.write(self.root, "README.md", "x\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "init")
        self.registry = os.path.join(self.root, ".git", "devteam")

    def tearDown(self):
        subprocess.run(["git", "worktree", "prune"], cwd=self.root, capture_output=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- repo helpers ---
    def write(self, base, rel, text):
        path = os.path.join(base, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return path

    def worktree(self, branch, path=None):
        """Add a worktree on a new branch; default location is beside the repo."""
        path = path or os.path.join(self.tmp, branch.replace("/", "-"))
        git(self.root, "worktree", "add", "-q", "-b", branch, path)
        return path

    def commit_in(self, cwd, rel, text="y\n"):
        self.write(cwd, rel, text)
        git(cwd, "add", ".")
        git(cwd, "commit", "-q", "-m", "c " + rel)

    def branches(self):
        return [b.strip().lstrip("*+ ").strip() for b in git(self.root, "branch").splitlines()]

    # --- running the scripts ---
    def cli(self, sid, *args, cwd=None, now=T):
        env = clean_env()
        if sid is not None:
            env["DEVTEAM_SESSION_ID"] = sid
        env["DEVTEAM_NOW"] = str(now)
        return subprocess.run([SH, CLI, *args], cwd=cwd or self.root, env=env,
                              capture_output=True, text=True, timeout=60)

    def register(self, sid, name, slice_="s1", stage="0", cwd=None, now=T):
        r = self.cli(sid, "register", "--name", name, "--slice", slice_, "--stage", stage, cwd=cwd, now=now)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def status(self, sid, cwd=None, now=T):
        r = self.cli(sid, "status", cwd=cwd, now=now)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.splitlines()

    def hook(self, event, sid, cwd, now=T, **extra):
        payload = {"session_id": sid, "cwd": cwd, "hook_event_name": event, **extra}
        env = clean_env()
        env["DEVTEAM_NOW"] = str(now)
        r = subprocess.run([SH, HOOK], input=json.dumps(payload), env=env, cwd=cwd,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def edit(self, sid, cwd, file_path, tool="Edit", now=T):
        tool_input = {"file_path": file_path}
        if tool == "Edit":
            tool_input.update(old_string="a", new_string="b")
        elif tool == "Write":
            tool_input.update(content="x")
        elif tool == "MultiEdit":
            tool_input.update(edits=[{"old_string": "a", "new_string": "b"}])
        return self.hook("PreToolUse", sid, cwd, now=now, tool_name=tool, tool_input=tool_input)

    def record(self, sid):
        with open(os.path.join(self.registry, "sessions", sid + ".json"), encoding="utf-8") as f:
            return json.loads(f.read())
