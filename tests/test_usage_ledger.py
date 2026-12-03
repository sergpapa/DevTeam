"""The skill value ledger and the size of every new file
(docs/specs/free-measurement.md criteria 14 and 15)."""
import glob
import json
import os
import re
import unittest

from usage.fixtures import ROOT, md_table

LEDGER = os.path.join(ROOT, "docs", "ledger.md")
VERDICTS = {"keep", "cut", "turn off", "trim", "no data"}
NUMBER = re.compile(r"^\d+(\.\d)?$")


def registered_hooks():
    with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as f:
        text = json.dumps(json.load(f))
    return set(re.findall(r"hooks/([\w.-]+\.sh)", text))


def fmt(x):
    """The report's number format: integers from 10 up, one decimal below 10, no trailing .0."""
    if x >= 10:
        return str(int(x + 0.5))
    return ("%.1f" % x).rstrip("0").rstrip(".") if round(x, 1) else "0"


def strings(value):
    """Every key and string value in a JSON document."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)
    elif isinstance(value, str):
        yield value


class Ledger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(LEDGER, encoding="utf-8") as f:
            cls.text = f.read()
        cls.cited = sorted(set(re.findall(r"docs/usage/([a-z0-9-]+-\d{4}-\d{2}-\d{2}\.json)", cls.text)))
        cls.snaps = []
        for name in cls.cited:
            path = os.path.join(ROOT, "docs", "usage", name)
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as f:
                    cls.snaps.append(json.load(f))

    def rows(self, first):
        return {r[first].strip("`"): r for r in md_table(self.text, first)}

    def verdict(self, row):
        return row["verdict"].strip("*`").lower()

    def check_rows(self, first, names):
        rows = self.rows(first)
        self.assertEqual(set(rows), set(names), "one row per %s, no more, no less" % first)
        for name, row in rows.items():
            where = "%s %s" % (first, name)
            self.assertIn(self.verdict(row), VERDICTS, "%s verdict: %r" % (where, row.get("verdict")))
            calls = row["calls per 30 days"]
            if calls == "n/a":
                self.assertEqual(self.verdict(row), "no data", "%s: n/a only on a no-data row" % where)
            else:
                self.assertRegex(calls, NUMBER, "%s calls" % where)
            self.assertRegex(row["cost"], r"\d", "%s cost needs a number" % where)
            self.assertGreaterEqual(len(row["evidence"].strip()), 20, "%s evidence is a reason" % where)
        return rows

    def rate(self, section, name, field):
        return sum(s[section].get(name, {}).get(field, 0) * 30 / s["window"]["days"] for s in self.snaps)

    def test_every_skill_has_a_row_matching_the_snapshots(self):
        rows = self.check_rows("skill", os.listdir(os.path.join(ROOT, "skills")))
        for name, row in rows.items():
            if row["calls per 30 days"] != "n/a":
                self.assertEqual(row["calls per 30 days"], fmt(self.rate("skills", "devteam:" + name, "calls")), name)

    def test_every_agent_has_a_row_matching_the_snapshots(self):
        names = [n[:-3] for n in os.listdir(os.path.join(ROOT, "agents")) if n.endswith(".md")]
        rows = self.check_rows("agent", names)
        for name, row in rows.items():
            if row["calls per 30 days"] != "n/a":
                self.assertEqual(row["calls per 30 days"], fmt(self.rate("agents", "devteam:" + name, "runs")), name)

    def test_every_registered_hook_has_a_row(self):
        hooks = registered_hooks()
        self.assertTrue({"route-hint.sh", "peers.sh", "money-gate.sh", "config-guard.sh"} <= hooks)
        self.check_rows("hook", hooks)

    def test_route_hint_and_refuter_are_judged(self):
        self.assertNotEqual(self.verdict(self.rows("hook")["route-hint.sh"]), "no data")
        self.assertNotEqual(self.verdict(self.rows("agent")["refuter"]), "no data")

    def test_cites_committed_schema_one_snapshots_without_paths(self):
        self.assertTrue(self.cited, "the ledger names the snapshot its numbers come from")
        self.assertEqual(len(self.snaps), len(self.cited), "every cited snapshot exists")
        for name in glob.glob(os.path.join(ROOT, "docs", "usage", "*.json")):
            with open(name, encoding="utf-8") as f:
                snap = json.load(f)
            self.assertEqual(snap["schema"], 1, name)
            for s in strings(snap):
                self.assertNotRegex(s, r"[/\\]|^[A-Za-z]:", "%s holds a path-like string %r" % (name, s))

    def test_debug_and_hygiene_runs_section(self):
        m = re.search(r"^## Real `?/debug`? and `?/hygiene`? runs\s*$(.*?)(?=^## |\Z)", self.text, re.M | re.S)
        self.assertIsNotNone(m, "a '## Real /debug and /hygiene runs' section")
        body = m.group(1)
        for skill in ("debug", "hygiene"):
            sub = re.search(r"(?ms)^### `?/%s`?\s*$(.*?)(?=^### |\Z)" % skill, body)
            self.assertIsNotNone(sub, "a ### /%s subsection" % skill)
            self.assertRegex(sub.group(1), r"\b2026-\d{2}-\d{2}\b", "/%s names the runs it read by date" % skill)


class Sizes(unittest.TestCase):
    def test_every_new_file_stays_under_350_lines(self):
        paths = (glob.glob(os.path.join(ROOT, "scripts", "**", "*.py"), recursive=True)
                 + glob.glob(os.path.join(ROOT, "tests", "test_usage_*.py"))
                 + glob.glob(os.path.join(ROOT, "tests", "usage", "*.py")) + [LEDGER])
        self.assertTrue(any(p.endswith("usage.py") for p in paths), "scripts/usage.py exists")
        for path in paths:
            self.assertTrue(os.path.isfile(path), path)
            with open(path, encoding="utf-8") as f:
                self.assertLessEqual(sum(1 for _ in f), 350, path)
