"""Regression tests for the slice 10 /code-review findings, all confirmed or
settled by the refute pass (docs/specs/free-measurement.md slice record)."""
import json
import os
import stat

from usage.fixtures import UsageCase, md_table, run, ts, usage

TIMEOUT_ENV = "DEVTEAM_USAGE_HOOK_TIMEOUT"


class Env(UsageCase):
    def set_env(self, name, value):
        old = os.environ.get(name)
        os.environ[name] = value
        self.addCleanup(lambda: os.environ.pop(name) if old is None else os.environ.__setitem__(name, old))

    def plugin(self, scripts, events):
        """A temporary plugin root: {name: body} scripts and a hooks.json registering them."""
        root = os.path.join(self.tmp, "plugin")
        os.makedirs(os.path.join(root, "hooks"))
        for name, body in scripts.items():
            path = os.path.join(root, "hooks", name)
            with open(path, "w", newline="\n") as f:
                f.write(body)
            os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        hooks = {event: [{"hooks": [{"type": "command", "command": "\"${CLAUDE_PLUGIN_ROOT}\"/hooks/" + name}]}]
                 for event, name in events.items()}
        with open(os.path.join(root, "hooks", "hooks.json"), "w") as f:
            json.dump({"hooks": hooks}, f)
        return root


class FailingHooks(Env):
    """Finding 1: a hook that fails is never reported as a cheap hook."""

    def test_failures_are_counted_and_a_good_hook_has_none(self):
        root = self.plugin({"bad.sh": "#!/bin/sh\ncat >/dev/null\nexit 2\n", "good.sh": "#!/bin/sh\ncat >/dev/null\n"},
                           {"SessionStart": "bad.sh", "UserPromptSubmit": "good.sh"})
        runs = {r["script"]: r for r in self.count("--time-hooks", "--plugin-root", root)["hook_timing"]["runs"]}
        self.assertEqual((runs["bad.sh"]["failures"], runs["good.sh"]["failures"]), (10, 0))

    def test_a_missing_script_counts_as_failures(self):
        root = self.plugin({}, {"SessionStart": "missing.sh"})
        runs = self.count("--time-hooks", "--plugin-root", root)["hook_timing"]["runs"]
        self.assertEqual(runs[0]["failures"], 10)

    def test_report_shows_failures(self):
        root = self.plugin({"bad.sh": "#!/bin/sh\nexit 2\n"}, {"SessionStart": "bad.sh"})
        out_dir = os.path.join(self.tmp, "out")
        code, _, err = run(["count", "--root", self.t.root, "--now", "2026-12-03T12:00:00Z", "--time-hooks",
                            "--plugin-root", root, "--label", "pc1", "--out", out_dir])
        self.assertEqual(code, 0, err)
        code, out, err = run(["report", os.path.join(out_dir, "pc1-2026-12-03.json")])
        self.assertEqual(code, 0, err)
        row = [r for r in md_table(out, "hook") if r["hook"].strip("`") == "bad.sh"][0]
        self.assertEqual(row["failures"], "10")


class Timeouts(Env):
    """Finding 2: a hung hook call is counted, never a crash."""

    def test_timing_counts_a_timeout_as_a_failure(self):
        self.set_env(TIMEOUT_ENV, "1")
        root = self.plugin({"slow.sh": "#!/bin/sh\nsleep 3\n"}, {"SessionStart": "slow.sh"})
        runs = self.count("--time-hooks", "--plugin-root", root)["hook_timing"]["runs"]
        self.assertEqual(runs[0]["failures"], 10)

    def test_replay_counts_timeouts(self):
        self.set_env(TIMEOUT_ENV, "1")
        root = self.plugin({"route-hint.sh": "#!/bin/sh\nsleep 3\n"}, {})
        self.t.prompt("p", "s1", "The build broke and I cannot tell why.", ts(10))
        self.t.prompt("p", "s2", "Rename getUser to fetchUser.", ts(9))
        rep = self.count("--replay-route-hint", "--plugin-root", root)["route_hint_replay"]
        self.assertEqual((rep["prompts"], rep["timeouts"], rep["hints"]), (2, 2, {}))

    def test_replay_without_timeouts_reports_zero(self):
        self.t.prompt("p", "s1", "Rename getUser to fetchUser.", ts(9))
        self.assertEqual(self.count("--replay-route-hint")["route_hint_replay"]["timeouts"], 0)


class MalformedSnapshots(Env):
    """Finding 3: a schema-1 file whose rows lack fields is an error, not a traceback."""

    def test_rows_missing_fields_exit_2(self):
        base = {"schema": 1, "label": "x", "window": {"days": 30, "end": "2026-12-03"}, "skills": {},
                "agents": {}, "hooks_logged": {},
                "activity": {"sessions": 1, "projects": 1, "prompts": 1, "tool_calls": {}}}
        bodies = {"short-skill.json": dict(base, skills={"devteam:x": {"calls": 1}}),
                  "empty-activity.json": dict(base, activity={}),
                  "short-hook.json": dict(base, hooks_logged={"a.sh": {"success": 1}})}
        for name, body in bodies.items():
            p = os.path.join(self.tmp, name)
            with open(p, "w") as f:
                json.dump(body, f)
            code, out, err = run(["report", p])
            self.assertEqual(code, 2, "%s: %s" % (name, err))
            self.assertIn(name, err)
            self.assertNotIn("Traceback", err)


class NoUuid(Env):
    """Finding 4: records without a uuid each count once (none were found in real transcripts)."""

    def test_uuid_less_prompts_and_hooks_all_count(self):
        for i in range(50):
            self.t.prompt("p", "s1", "prompt %d" % i, ts(60 - i), uuid=None)
        mg = "\"${CLAUDE_PLUGIN_ROOT}\"/hooks/money-gate.sh"
        for i in range(50):
            self.t.hook("p", "s1", ts(5), "hook_success", mg, 10, stdout="x")
        for path in [self.t.path("p", "s1")]:
            with open(path, encoding="utf-8") as f:
                lines = [json.loads(l) for l in f]
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                for rec in lines:
                    rec.pop("uuid", None)
                    f.write(json.dumps(rec) + "\n")
        snap = self.count()
        self.assertEqual(snap["activity"]["prompts"], 50)
        self.assertEqual(snap["hooks_logged"]["money-gate.sh"]["success"], 50)


class OtherActiveMinutes(Env):
    """Finding 5: two private skills folded into `other` keep separate timelines."""

    def test_gaps_between_different_private_skills_are_not_counted(self):
        for minutes_ago, skill in ((60, "private-a"), (58, "private-a"), (57, "private-b"), (55, "private-b")):
            self.t.assistant("p", "s1", ts(minutes_ago), usage(out=1), skill=skill)
        self.assertAlmostEqual(self.count()["skills"]["other"]["active_minutes"], 4, places=3)
