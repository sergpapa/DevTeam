"""`usage.py count --out`, `report` and `runs`
(docs/specs/free-measurement.md criteria 11-13)."""
import json
import os
import socket

from usage.fixtures import NOW, UsageCase, md_table, run, ts, usage

FEATURE = "devteam:feature"
SECRETS = ["SECRET-PROMPT-TEXT", "ProjectZebra", "alice", "sess-zebra-0001", "my-private-skill",
           "my-private-agent", "private-hook.sh", "C:\\\\Users", "C--Users",
           "zz-private-two", "acme-internal", "acme_custom_tool", "acme-proxy-model", "sess-zebra-0002"]


class Snapshot(UsageCase):
    def populate(self):
        cwd = "C:\\Users\\alice\\Projects\\ProjectZebra"
        project = "C--Users-alice-Projects-ProjectZebra"
        self.t.prompt(project, "sess-zebra-0001", "SECRET-PROMPT-TEXT please", ts(30), cwd=cwd)
        self.t.skill_call(project, "sess-zebra-0001", ts(29), FEATURE, cwd=cwd)
        self.t.skill_call(project, "sess-zebra-0001", ts(28), "my-private-skill", cwd=cwd)
        self.t.skill_call(project, "sess-zebra-0001", ts(27), "code-review", cwd=cwd)
        self.t.assistant(project, "sess-zebra-0001", ts(26), usage(out=5), skill="my-private-skill", cwd=cwd)
        self.t.subagent(project, "sess-zebra-0001", "a1", "my-private-agent", "SECRET-PROMPT-TEXT", [(ts(25), usage(out=3))], cwd=cwd)
        self.t.subagent(project, "sess-zebra-0001", "a2", "general-purpose", "Find it.", [(ts(24), usage(out=4))], cwd=cwd)
        self.t.subagent(project, "sess-zebra-0001", "a3", "devteam:test-guardian", "PRE", [(ts(23), usage(out=6))], cwd=cwd)
        self.t.hook(project, "sess-zebra-0001", ts(22), "hook_success", "/home/alice/private-hook.sh", 40, stdout="x")
        self.t.hook(project, "sess-zebra-0001", ts(21), "hook_success", "\"${CLAUDE_PLUGIN_ROOT}\"/hooks/money-gate.sh", 90, stdout="{}")
        self.t.skill_call(project, "sess-zebra-0002", ts(20), "zz-private-two", cwd=cwd)
        self.t.assistant(project, "sess-zebra-0002", ts(19), usage(out=2),
                         [self.t.tool_use("mcp__acme-internal__lookup", q="x"), self.t.tool_use("Read", file_path="a"),
                          self.t.tool_use("Grep", pattern="b"), self.t.tool_use("acme_custom_tool", q="y")],
                         cwd=cwd, model="acme-proxy-model")
        self.t.subagent(project, "sess-zebra-0002", "a4", "Explore", "Find.", [(ts(18), usage())], cwd=cwd)
        self.t.subagent(project, "sess-zebra-0002", "a5", "Plan", "Plan.", [(ts(17), usage())], cwd=cwd)

    def write(self, label="pc1", *extra):
        out = os.path.join(self.tmp, "out dir")
        code, stdout, err = run(["count", "--root", self.t.root, "--now", NOW, "--label", label, "--out", out] + list(extra))
        return code, out, err

    def test_file_name_and_content(self):
        self.populate()
        code, out, err = self.write()
        self.assertEqual(code, 0, err)
        self.assertEqual(os.listdir(out), ["pc1-2026-12-03.json"])
        with open(os.path.join(out, "pc1-2026-12-03.json"), encoding="utf-8") as f:
            snap = json.load(f)
        self.assertEqual((snap["schema"], snap["label"]), (1, "pc1"))
        self.assertEqual(snap["skills"][FEATURE]["calls"], 1)
        self.assertEqual(snap["skills"]["code-review"]["calls"], 1)
        other = snap["skills"]["other"]
        self.assertEqual((other["calls"], other["sessions"], other["projects"]), (2, 2, 1),
                         "two private skills fold into one row; sessions and projects counted once")
        self.assertEqual(other["main"]["output"], 5)
        self.assertEqual((snap["agents"]["Explore"]["runs"], snap["agents"]["Plan"]["runs"]), (1, 1))
        self.assertEqual(snap["activity"]["tool_calls"]["other"], 2, "the MCP tool and a lower-case name fold")
        self.assertEqual((snap["activity"]["tool_calls"]["Read"], snap["activity"]["tool_calls"]["Grep"]), (1, 1))
        self.assertEqual(snap["activity"]["tool_calls"]["Skill"], 4)
        self.assertEqual(snap["agents"]["other"]["runs"], 1)
        self.assertEqual(snap["agents"]["general-purpose"]["runs"], 1)
        self.assertEqual(snap["agents"]["devteam:test-guardian"]["runs"], 1)
        self.assertEqual(snap["hooks_logged"]["other"]["success"], 1)
        self.assertEqual(snap["hooks_logged"]["money-gate.sh"]["success"], 1)

    def test_no_prompt_path_project_session_or_host_leaks(self):
        self.populate()
        code, out, err = self.write("pc1", "--replay-route-hint")
        self.assertEqual(code, 0, err)
        with open(os.path.join(out, "pc1-2026-12-03.json"), encoding="utf-8") as f:
            text = f.read()
        host = socket.gethostname()
        for secret in SECRETS + ([host] if len(host) >= 6 else []):
            self.assertNotIn(secret.lower(), text.lower(), secret)

    def test_json_on_stdout_is_filtered_the_same_way(self):
        self.populate()
        text = json.dumps(self.count())
        for secret in SECRETS:
            self.assertNotIn(secret.lower(), text.lower(), secret)

    def test_bad_labels_write_nothing(self):
        self.populate()
        for label in ("Bad Label", "../up", "a/b", "", "UPPER", "x.json"):
            code, out, err = self.write(label)
            self.assertEqual(code, 2, "label %r: %s" % (label, err))
            self.assertIn("label", err.lower(), "the error names the bad label")
            self.assertNotIn("Traceback", err)
            self.assertFalse(os.path.exists(out) and os.listdir(out), label)

    def test_out_without_label_is_refused(self):
        out = os.path.join(self.tmp, "o")
        code, _, err = run(["count", "--root", self.t.root, "--now", NOW, "--out", out])
        self.assertEqual(code, 2)
        self.assertIn("--label", err)
        self.assertFalse(os.path.exists(out) and os.listdir(out))


def snap(label, days, skills=None, agents=None, hooks=None, activity=None, timing=None):
    tokens = {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "usd": 0.0}
    base = {"schema": 1, "label": label, "window": {"start": "x", "end": "y", "days": days},
            "skipped_lines": 0, "activity": activity or {"sessions": 1, "projects": 1, "prompts": 0, "tool_calls": {}},
            "prices": {}, "unpriced_models": [], "skills": {}, "agents": {}, "hooks_logged": hooks or {},
            "route_hint_replay": None, "peers_overlap": {"prompts_with_live_peer": 0, "sessions_with_live_peer": 0},
            "hook_timing": timing}
    for name, (calls, usd) in (skills or {}).items():
        base["skills"][name] = {"calls": calls, "sessions": 1, "projects": 1, "turns": 1, "active_minutes": 0,
                                "main": dict(tokens, usd=usd), "subagents": dict(tokens)}
    for name, (runs, usd) in (agents or {}).items():
        base["agents"][name] = {"runs": runs, "tokens": dict(tokens, usd=usd), "usd_median": usd,
                                "minutes_median": 1, "minutes_total": runs}
    return base


class Report(UsageCase):
    def report(self, *snaps):
        paths = []
        for s in snaps:
            p = os.path.join(self.tmp, "%s.json" % s["label"])
            with open(p, "w", encoding="utf-8") as f:
                json.dump(s, f)
            paths.append(p)
        code, out, err = run(["report"] + paths)
        self.assertEqual(code, 0, err)
        return out

    def test_machines_total_and_rate(self):
        out = self.report(snap("pc1", 30, {FEATURE: (10, 4.0)}), snap("pc2", 15, {FEATURE: (5, 1.0)}))
        row = {r["skill"].strip("`"): r for r in md_table(out, "skill")}[FEATURE]
        self.assertEqual((row["pc1"], row["pc2"], row["total"], row["per 30 days"]), ("10", "5", "15", "20"))

    def test_a_skill_on_one_machine_only(self):
        out = self.report(snap("pc1", 30, {FEATURE: (10, 4.0)}), snap("pc2", 30, {"devteam:debug": (2, 1.0)}))
        rows = {r["skill"].strip("`"): r for r in md_table(out, "skill")}
        self.assertEqual((rows["devteam:debug"]["pc1"], rows["devteam:debug"]["total"]), ("0", "2"))

    def test_agents_table(self):
        out = self.report(snap("pc1", 30, agents={"devteam:refuter": (2, 0.5)}))
        row = {r["agent"].strip("`"): r for r in md_table(out, "agent")}["devteam:refuter"]
        self.assertEqual((row["pc1"], row["total"], row["per 30 days"]), ("2", "2", "2"))

    def test_hook_time_per_30_days(self):
        act = {"sessions": 4, "projects": 1, "prompts": 100,
               "tool_calls": {"Bash": 50, "PowerShell": 10, "Edit": 20, "Write": 5, "Read": 999}}
        timing = {"baseline_ms": 50, "runs": [
            {"script": "route-hint.sh", "event": "UserPromptSubmit", "matcher": None, "tool": None, "ms_median": 200},
            {"script": "peers.sh", "event": "PreToolUse", "matcher": "Bash|PowerShell|Write|Edit|MultiEdit", "tool": "Bash", "ms_median": 100},
            {"script": "peers.sh", "event": "PreToolUse", "matcher": "Bash|PowerShell|Write|Edit|MultiEdit", "tool": "Edit", "ms_median": 120},
            {"script": "money-gate.sh", "event": "PreToolUse", "matcher": "Bash", "tool": "Bash", "ms_median": 80},
            {"script": "peers.sh", "event": "SessionStart", "matcher": None, "tool": None, "ms_median": 90}]}
        out = self.report(snap("pc1", 15, activity=act, timing=timing))
        rows = {(r["hook"].strip("`"), r["event"]): r for r in md_table(out, "hook")}
        self.assertEqual(rows[("route-hint.sh", "UserPromptSubmit")]["events per 30 days"], "200")
        self.assertEqual(rows[("route-hint.sh", "UserPromptSubmit")]["seconds per 30 days"], "40")
        self.assertEqual(rows[("peers.sh", "PreToolUse Bash")]["events per 30 days"], "120")
        self.assertEqual(rows[("peers.sh", "PreToolUse Edit")]["events per 30 days"], "50")
        self.assertEqual(rows[("money-gate.sh", "PreToolUse Bash")]["events per 30 days"], "100",
                         "PowerShell is not in money-gate's matcher here")
        self.assertEqual(rows[("peers.sh", "SessionStart")]["events per 30 days"], "8")

    def test_dollars_per_30_days(self):
        out = self.report(snap("pc1", 30, {FEATURE: (10, 4.0)}), snap("pc2", 15, {FEATURE: (5, 1.0)}))
        row = {r["skill"].strip("`"): r for r in md_table(out, "skill")}[FEATURE]
        self.assertEqual(row["usd per 30 days"], "6")
        out = self.report(snap("pc1", 30, agents={"devteam:refuter": (2, 0.5)}))
        row = {r["agent"].strip("`"): r for r in md_table(out, "agent")}["devteam:refuter"]
        self.assertEqual(row["usd per 30 days"], "0.5")

    def test_rounding(self):
        out = self.report(snap("pc1", 60, {"devteam:a": (1, 0), "devteam:b": (5, 0), "devteam:c": (26, 0),
                                           "devteam:d": (40, 0)}))
        rows = {r["skill"].strip("`"): r["per 30 days"] for r in md_table(out, "skill")}
        self.assertEqual((rows["devteam:a"], rows["devteam:b"], rows["devteam:c"], rows["devteam:d"]),
                         ("0.5", "2.5", "13", "20"))

    def test_hook_timing_from_two_machines(self):
        act = {"sessions": 1, "projects": 1, "prompts": 30, "tool_calls": {}}
        t1 = {"baseline_ms": 50, "runs": [{"script": "route-hint.sh", "event": "UserPromptSubmit",
                                           "matcher": None, "tool": None, "ms_median": 200}]}
        t2 = {"baseline_ms": 5, "runs": [{"script": "route-hint.sh", "event": "UserPromptSubmit",
                                          "matcher": None, "tool": None, "ms_median": 20}]}
        out = self.report(snap("pc1", 30, activity=act, timing=t1), snap("pc2", 30, activity=act, timing=t2))
        rows = {r["machine"]: r for r in md_table(out, "hook") if r["hook"].strip("`") == "route-hint.sh"}
        self.assertEqual((rows["pc1"]["seconds per 30 days"], rows["pc2"]["seconds per 30 days"]), ("6", "0.6"))

    def test_files_that_are_not_snapshots_are_errors_not_crashes(self):
        bodies = {"bad.json": "{nope", "empty-object.json": "{}", "array.json": "[]",
                  "schema-two.json": json.dumps(dict(snap("x", 30), schema=2))}
        for name, body in bodies.items():
            p = os.path.join(self.tmp, name)
            with open(p, "w") as f:
                f.write(body)
            code, out, err = run(["report", p])
            self.assertEqual(code, 2, name)
            self.assertIn(name, err)
            self.assertNotIn("Traceback", err)
        code, out, err = run(["report", os.path.join(self.tmp, "missing.json")])
        self.assertEqual(code, 2)
        self.assertIn("missing.json", err)
        self.assertNotIn("Traceback", err)


class Runs(UsageCase):
    def test_one_line_per_session_with_edits_and_tests(self):
        self.t.skill_call("p", "s1", ts(30), "devteam:debug")
        blocks = [self.t.tool_use("Edit", file_path="a.py", old_string="1", new_string="2"),
                  self.t.tool_use("Write", file_path="t.py", content=""),
                  self.t.tool_use("Bash", command="python -m pytest -q tests/test_a.py"),
                  self.t.tool_use("Bash", command="git status")]
        self.t.assistant("p", "s1", ts(29), usage(out=100), blocks, skill="devteam:debug")
        self.t.assistant("p", "s1", ts(28), usage(out=50), [self.t.tool_use("Bash", command="npm test")], skill="devteam:debug")
        self.t.assistant("p", "s1", ts(27), usage(out=9), [self.t.tool_use("Edit", file_path="b")], skill=FEATURE)
        self.t.skill_call("p", "s2", ts(20), FEATURE)
        before = set(os.listdir(self.tmp))
        code, out, err = run(["runs", "devteam:debug", "--root", self.t.root, "--now", NOW], cwd=self.tmp)
        self.assertEqual(code, 0, err)
        lines = [l for l in out.splitlines() if l.startswith("2026-")]
        self.assertEqual(len(lines), 1, out)
        for part in ("turns=2", "tokens=150", "edits=2", "tests=2"):
            self.assertIn(part, lines[0].split())
        self.assertIn(self.t.path("p", "s1"), lines[0])
        self.assertEqual(set(os.listdir(self.tmp)), before, "runs writes no file")

    def test_no_runs_prints_none(self):
        code, out, err = run(["runs", "devteam:debug", "--root", self.t.root, "--now", NOW])
        self.assertEqual(code, 0, err)
        self.assertEqual([l for l in out.splitlines() if l.startswith("2026-")], [])

    def test_each_test_command_style_counts_and_look_alikes_do_not(self):
        positives = ["python -m unittest discover -s tests", "go test ./...", "cargo test", "node --test",
                     "pnpm run test", "sh tests/money-gate.test.sh", "bash test/run.sh", "npx vitest run",
                     "dotnet test", "yarn test", "bundle exec rspec", "vendor/bin/phpunit", "npx jest -i",
                     "npx mocha"]
        negatives = ["git status", "echo test", "cat tests/readme.md", "ls tests", "grep -r pytest docs"]
        blocks = [self.t.tool_use("Bash", command=c) for c in positives + negatives]
        blocks.append(self.t.tool_use("PowerShell", command="pytest -x"))
        self.t.assistant("p", "s1", ts(10), usage(out=1), blocks, skill="devteam:debug")
        code, out, err = run(["runs", "devteam:debug", "--root", self.t.root, "--now", NOW])
        self.assertEqual(code, 0, err)
        line = [l for l in out.splitlines() if l.startswith("2026-")][0]
        self.assertIn("tests=%d" % (len(positives) + 1), line.split())
        self.assertIn("edits=0", line.split())

    def test_chained_commands_are_split_into_segments(self):
        commands = ["cd x && pytest -q", "git add . ; npm test", "true || cargo test", "make | tee log",
                    "CI=1 npx vitest run", "echo pytest && echo done"]
        blocks = [self.t.tool_use("Bash", command=c) for c in commands]
        self.t.assistant("p", "s1", ts(10), usage(out=1), blocks, skill="devteam:debug")
        code, out, err = run(["runs", "devteam:debug", "--root", self.t.root, "--now", NOW])
        self.assertEqual(code, 0, err)
        line = [l for l in out.splitlines() if l.startswith("2026-")][0]
        self.assertIn("tests=4", line.split())
