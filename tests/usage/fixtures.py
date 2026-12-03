"""Builds fake Claude Code transcript roots for the usage-script tests
(docs/specs/free-measurement.md).

Records copy the shapes seen in real transcripts: one assistant record per
content block with the same message id and usage, `attributionSkill` and
`attributionAgent` on assistant records, hook attachments with a `command`,
and `cost-state` records with per-model tokens and dollars.
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "usage.py")
NOW = "2026-12-03T12:00:00Z"
NOW_DT = dt.datetime(2026, 12, 3, 12, 0, 0, tzinfo=dt.timezone.utc)
OPUS = {"input": 4.0, "output": 20.0, "cache_read": 0.2, "cache_write_5m": 5.0, "cache_write_1h": 8.0}
SONNET = {"input": 2.0, "output": 10.0, "cache_read": 0.1, "cache_write_5m": 2.5, "cache_write_1h": 4.0}
MG = "\"${CLAUDE_PLUGIN_ROOT}\"/hooks/money-gate.sh"


def ts(minutes_ago=0.0, days_ago=0.0):
    t = NOW_DT - dt.timedelta(minutes=minutes_ago, days=days_ago)
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def usage(inp=0, out=0, read=0, w5=0, w1h=0):
    return {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": read,
            "cache_creation_input_tokens": w5 + w1h,
            "cache_creation": {"ephemeral_5m_input_tokens": w5, "ephemeral_1h_input_tokens": w1h}}


def cost(u, prices=OPUS):
    return (u["input_tokens"] * prices["input"] + u["output_tokens"] * prices["output"]
            + u["cache_read_input_tokens"] * prices["cache_read"]
            + u["cache_creation"]["ephemeral_5m_input_tokens"] * prices["cache_write_5m"]
            + u["cache_creation"]["ephemeral_1h_input_tokens"] * prices["cache_write_1h"]) / 1e6


class Transcripts:
    """A temporary ~/.claude/projects tree. Each helper appends one record."""

    def __init__(self, base):
        self.root = os.path.join(base, "projects")
        os.makedirs(self.root)
        self.n = 0

    def _uid(self, prefix="u"):
        self.n += 1
        return "%s-%04d" % (prefix, self.n)

    def path(self, project, session, agent=None):
        if agent:
            return os.path.join(self.root, project, session, "subagents", "agent-%s.jsonl" % agent)
        return os.path.join(self.root, project, session + ".jsonl")

    def write(self, project, session, record, agent=None, raw=None):
        p = self.path(project, session, agent)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write((raw if raw is not None else json.dumps(record)) + "\n")
        return p

    def base(self, session, when, cwd, sidechain=False):
        return {"sessionId": session, "timestamp": when, "cwd": cwd, "uuid": self._uid(),
                "isSidechain": sidechain, "version": "2.1.334", "userType": "external"}

    def prompt(self, project, session, text, when, cwd="C:\\Repo\\app", **extra):
        rec = self.base(session, when, cwd)
        rec.update({"type": "user", "message": {"role": "user", "content": text}, "promptId": self._uid("p")})
        rec.update(extra)
        return self.write(project, session, rec)

    def assistant(self, project, session, when, u, blocks=None, skill=None, agent_type=None,
                  agent=None, cwd="C:\\Repo\\app", model="claude-opus-5-5", msg_id=None):
        """One API message, written as one record per content block (the real shape)."""
        msg_id = msg_id or self._uid("msg")
        blocks = blocks or [{"type": "text", "text": "ok"}]
        for block in blocks:
            rec = self.base(session, when, cwd, sidechain=bool(agent))
            rec.update({"type": "assistant", "requestId": "req-" + msg_id,
                        "message": {"id": msg_id, "model": model, "role": "assistant",
                                    "content": [block], "usage": u}})
            if skill:
                rec["attributionSkill"] = skill
                rec["attributionPlugin"] = skill.split(":")[0] if ":" in skill else None
            if agent_type:
                rec["attributionAgent"] = agent_type
            self.write(project, session, rec, agent)
        return msg_id

    def skill_call(self, project, session, when, skill, cwd="C:\\Repo\\app", agent=None, u=None):
        block = {"type": "tool_use", "id": self._uid("toolu"), "name": "Skill", "input": {"skill": skill}}
        return self.assistant(project, session, when, u or usage(), [block], cwd=cwd, agent=agent)

    def tool_use(self, name, **inp):
        return {"type": "tool_use", "id": self._uid("toolu"), "name": name, "input": inp}

    def subagent(self, project, session, agent, agent_type, first_prompt, records, cwd="C:\\Repo\\app"):
        """A subagent file: its first prompt, then (minutes_ago, usage) assistant messages."""
        rec = self.base(session, records[0][0], cwd, sidechain=True)
        rec.update({"type": "user", "agentId": agent, "message": {"role": "user", "content": first_prompt}})
        self.write(project, session, rec, agent)
        for when, u in records:
            self.assistant(project, session, when, u, agent_type=agent_type, agent=agent, cwd=cwd)

    def hook(self, project, session, when, kind, command, duration_ms=None, stdout=""):
        rec = self.base(session, when, "C:\\Repo\\app")
        att = {"type": kind, "hookName": "PreToolUse:Bash", "hookEvent": "PreToolUse",
               "toolUseID": self._uid("toolu"), "command": command}
        if duration_ms is not None:
            att["durationMs"] = duration_ms
        if kind == "hook_success":
            att.update({"stdout": stdout, "stderr": "", "exitCode": 0})
        if kind == "hook_cancelled":
            att.update({"timedOut": True, "timeoutMs": 10000})
        rec.update({"type": "attachment", "attachment": att})
        return self.write(project, session, rec)

    def cost_state(self, project, session, model, u, prices=OPUS, usd=None):
        mu = {"inputTokens": u["input_tokens"], "outputTokens": u["output_tokens"],
              "cacheReadInputTokens": u["cache_read_input_tokens"],
              "cacheCreationInputTokens": u["cache_creation_input_tokens"],
              "cacheCreationEphemeral5mInputTokens": u["cache_creation"]["ephemeral_5m_input_tokens"],
              "cacheCreationEphemeral1hInputTokens": u["cache_creation"]["ephemeral_1h_input_tokens"],
              "webSearchRequests": 0, "costUSD": cost(u, prices) if usd is None else usd}
        rec = {"type": "cost-state", "sessionId": session, "totalCostUSD": mu["costUSD"], "modelUsage": {model: mu}}
        return self.write(project, session, rec)

    def opus_prices(self, project="p-prices", n=6):
        """Enough cost-state records, with varied mixes, for Opus prices to be solvable."""
        for i in range(n):
            u = usage(inp=100 + 37 * i, out=500 + 91 * i * i, read=10000 + 777 * ((i * i * i) % 7),
                      w5=200 * (i % 3), w1h=3000 + 450 * ((i * 7) % 5))
            self.cost_state(project, "price-%d" % i, "claude-opus-5-5", u)


def run(args, cwd=None, timeout=600):
    """(exit code, stdout, stderr) of `python scripts/usage.py ARGS`."""
    out = subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, cwd=cwd,
                         timeout=timeout, encoding="utf-8", errors="replace")
    return out.returncode, out.stdout, out.stderr


class UsageCase(unittest.TestCase):
    """A fresh transcript root per test, and the snapshot JSON of `count` over it."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="usage-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.t = Transcripts(self.tmp)

    def count(self, *extra, ok=True):
        code, out, err = run(["count", "--root", self.t.root, "--now", NOW, "--json"] + list(extra))
        if ok:
            self.assertEqual(code, 0, err)
            return json.loads(out)
        return code, out, err

    def assertTokens(self, got, inp, cw, cr, out):
        self.assertEqual((got["input"], got["cache_write"], got["cache_read"], got["output"]), (inp, cw, cr, out))


def cells(line):
    """Cells of one Markdown table row; a `|` inside backticks or written `\\|` does not split."""
    out, cur, code, prev = [], "", False, ""
    for ch in line.strip().strip("|"):
        if ch == "`":
            code = not code
        if ch == "|" and not code and prev != "\\":
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
        prev = ch
    return out + [cur.strip()]


def md_table(text, first_header):
    """Rows (as dicts keyed by header) of the first Markdown table whose first header cell is `first_header`."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        head = cells(line)
        if line.strip().startswith("|") and head[0].lower() == first_header.lower():
            rows = []
            for body in lines[i + 2:]:
                if not body.strip().startswith("|"):
                    break
                rows.append(dict(zip([c.lower() for c in head], cells(body))))
            return rows
    raise AssertionError("no table starting with %r in:\n%s" % (first_header, text))
