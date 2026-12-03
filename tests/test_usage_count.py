"""`usage.py count`: reading, de-duplication, skills, agents, logged hooks,
activity and prices (docs/specs/free-measurement.md criteria 1-7)."""
import os

from usage.fixtures import MG, NOW, OPUS, SONNET, UsageCase, cost, run, ts, usage

FEATURE = "devteam:feature"


class Reading(UsageCase):
    def test_window_keeps_records_inside_and_drops_older_ones(self):
        self.t.skill_call("p", "s1", ts(days_ago=29), FEATURE)
        self.t.skill_call("p", "s2", ts(days_ago=31), FEATURE)
        snap = self.count()
        self.assertEqual(snap["skills"][FEATURE]["calls"], 1)
        self.assertEqual(snap["window"]["days"], 30)
        self.assertTrue(snap["window"]["end"].startswith("2026-12-03"))

    def test_days_flag_widens_the_window(self):
        self.t.skill_call("p", "s1", ts(days_ago=29), FEATURE)
        self.t.skill_call("p", "s2", ts(days_ago=31), FEATURE)
        snap = self.count("--days", "40")
        self.assertEqual(snap["skills"][FEATURE]["calls"], 2)
        self.assertEqual(snap["window"]["days"], 40)

    def test_bad_lines_are_skipped_and_counted(self):
        self.t.skill_call("p", "s1", ts(5), FEATURE)
        for raw in ["{not json", "", "[1, 2]", "\"a string\"", "null", "{\"type\": \"assistant\"}"]:
            self.t.write("p", "s1", None, raw=raw)
        snap = self.count()
        self.assertEqual(snap["skills"][FEATURE]["calls"], 1)
        self.assertEqual(snap["skipped_lines"], 4, "garbage, an array, a string and null are not objects")

    def test_subagent_files_are_read(self):
        self.t.skill_call("p", "s1", ts(5), FEATURE, agent="a1")
        self.assertEqual(self.count()["skills"][FEATURE]["calls"], 1)

    def test_missing_root_gives_zero_counts(self):
        snap = self.count("--root", os.path.join(self.tmp, "nowhere"))
        self.assertEqual(snap["skills"], {})
        self.assertEqual(snap["activity"]["prompts"], 0)
        self.assertEqual(snap["activity"]["sessions"], 0)

    def test_path_with_spaces_and_unicode_text(self):
        self.t.root = os.path.join(self.tmp, "dir with space")
        os.makedirs(self.t.root)
        self.t.prompt("p é", "s1", "Fix the \"quoted\" path C:\\temp\\x and café", ts(5))
        snap = self.count("--root", self.t.root)
        self.assertEqual(snap["activity"]["prompts"], 1)


class Window(UsageCase):
    """The window applies to every kind of record, inclusive at both ends."""

    def add_all(self, when, tag):
        p, s = "p" + tag, "s" + tag
        self.t.prompt(p, s, "typed " + tag, when)
        self.t.assistant(p, s, when, usage(out=100), [self.t.tool_use("Bash", command="ls")], skill=FEATURE)
        self.t.skill_call(p, s, when, FEATURE)
        self.t.hook(p, s, when, "hook_success", MG, 50, stdout="x")
        self.t.subagent(p, s, "a" + tag, "devteam:test-guardian", "PRE", [(when, usage(out=7))])

    def test_old_and_future_records_count_nowhere(self):
        self.add_all(ts(days_ago=31), "old")
        self.add_all(ts(-10), "future")
        snap = self.count()
        self.assertEqual((snap["skills"], snap["agents"], snap["hooks_logged"]), ({}, {}, {}))
        self.assertEqual(snap["activity"], {"sessions": 0, "projects": 0, "prompts": 0, "tool_calls": {}})
        self.assertEqual(snap["peers_overlap"], {"prompts_with_live_peer": 0, "sessions_with_live_peer": 0})

    def test_records_on_both_edges_count(self):
        self.add_all(ts(days_ago=30), "start")
        self.add_all(ts(0), "end")
        snap = self.count()
        row = snap["skills"][FEATURE]
        self.assertEqual((row["calls"], row["turns"], row["main"]["output"]), (2, 2, 200))
        self.assertEqual(snap["agents"]["devteam:test-guardian"]["runs"], 2)
        self.assertEqual(snap["hooks_logged"]["money-gate.sh"]["success"], 2)
        self.assertEqual(snap["activity"]["prompts"], 2)
        self.assertEqual(snap["activity"]["tool_calls"], {"Bash": 2, "Skill": 2})


class Dedup(UsageCase):
    def test_usage_counts_once_per_message_however_many_blocks(self):
        u = usage(inp=10, out=100, read=1000, w1h=50)
        blocks = [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "a"},
                  self.t.tool_use("Bash", command="ls")]
        self.t.assistant("p", "s1", ts(5), u, blocks, skill=FEATURE)
        main = self.count()["skills"][FEATURE]["main"]
        self.assertTokens(main, 10, 50, 1000, 100)
        self.assertEqual(self.count()["skills"][FEATURE]["turns"], 1)

    def test_two_messages_both_count(self):
        u = usage(inp=10, out=100)
        self.t.assistant("p", "s1", ts(5), u, skill=FEATURE)
        self.t.assistant("p", "s1", ts(4), u, skill=FEATURE)
        snap = self.count()
        self.assertTokens(snap["skills"][FEATURE]["main"], 20, 0, 0, 200)
        self.assertEqual(snap["skills"][FEATURE]["turns"], 2)

    def test_a_message_copied_into_a_forked_session_file_counts_once(self):
        u = usage(out=100)
        self.t.assistant("p", "s1", ts(5), u, skill=FEATURE, msg_id="msg-shared")
        self.t.assistant("p", "s2", ts(5), u, skill=FEATURE, msg_id="msg-shared")
        self.assertEqual(self.count()["skills"][FEATURE]["main"]["output"], 100)

    def test_dollars_count_once_per_multi_block_message_in_skills_and_agents(self):
        self.t.opus_prices()
        u = usage(inp=10, out=1000, read=5000, w1h=300)
        blocks = [{"type": "text", "text": "a"}, self.t.tool_use("Bash", command="ls"), self.t.tool_use("Read", file_path="x")]
        self.t.assistant("p", "s1", ts(5), u, blocks, skill=FEATURE)
        self.t.assistant("p", "s1", ts(4), u, blocks, agent_type="devteam:test-guardian", agent="a1")
        snap = self.count()
        self.assertAlmostEqual(snap["skills"][FEATURE]["main"]["usd"], cost(u), places=6)
        self.assertAlmostEqual(snap["agents"]["devteam:test-guardian"]["tokens"]["usd"], cost(u), places=6)


class Skills(UsageCase):
    def test_calls_sessions_projects(self):
        self.t.skill_call("p1", "s1", ts(50), FEATURE, cwd="C:\\Repo\\one")
        self.t.skill_call("p1", "s1", ts(40), FEATURE, cwd="C:\\Repo\\one")
        self.t.skill_call("p2", "s2", ts(30), FEATURE, cwd="C:\\Repo\\two")
        self.t.skill_call("p3", "s3", ts(20), FEATURE, cwd="C:\\Repo\\one\\.claude\\worktrees\\wt-a")
        self.t.skill_call("p1", "s1", ts(10), "devteam:debug", cwd="C:\\Repo\\one")
        row = self.count()["skills"][FEATURE]
        self.assertEqual((row["calls"], row["sessions"], row["projects"]), (4, 3, 2),
                         "a worktree of repo one is the same project")
        self.assertEqual(self.count()["skills"]["devteam:debug"]["calls"], 1)

    def test_main_and_subagent_tokens_are_separate(self):
        self.t.assistant("p", "s1", ts(10), usage(out=100), skill=FEATURE)
        self.t.assistant("p", "s1", ts(9), usage(out=7), skill=FEATURE, agent_type="devteam:test-guardian", agent="a1")
        row = self.count()["skills"][FEATURE]
        self.assertEqual(row["main"]["output"], 100)
        self.assertEqual(row["subagents"]["output"], 7)

    def test_dollars_use_solved_prices_and_split_cache_writes(self):
        self.t.opus_prices()
        u = usage(inp=1000, out=2000, read=100000, w5=3000, w1h=4000)
        self.t.assistant("p", "s1", ts(5), u, skill=FEATURE)
        self.assertAlmostEqual(self.count()["skills"][FEATURE]["main"]["usd"], cost(u), places=6)

    def test_unattributed_messages_belong_to_no_skill(self):
        self.t.assistant("p", "s1", ts(5), usage(out=100))
        self.assertEqual(self.count()["skills"], {})

    def test_active_minutes_cap_each_gap_at_five(self):
        for minutes_ago in (60, 58, 38, 37):
            self.t.assistant("p", "s1", ts(minutes_ago), usage(out=1), skill=FEATURE)
        self.assertAlmostEqual(self.count()["skills"][FEATURE]["active_minutes"], 2 + 5 + 1, places=3)

    def test_active_minutes_do_not_bridge_sessions(self):
        self.t.assistant("p", "s1", ts(30), usage(out=1), skill=FEATURE)
        self.t.assistant("p", "s2", ts(29), usage(out=1), skill=FEATURE)
        self.assertEqual(self.count()["skills"][FEATURE]["active_minutes"], 0)

    def test_active_minutes_ignore_subagent_records_and_file_order(self):
        for minutes_ago in (37, 60, 38, 58):
            self.t.assistant("p", "s1", ts(minutes_ago), usage(out=1), skill=FEATURE)
        for minutes_ago in (59, 50, 45, 40):
            self.t.assistant("p", "s1", ts(minutes_ago), usage(out=1), skill=FEATURE,
                             agent_type="devteam:test-guardian", agent="a1")
        self.assertAlmostEqual(self.count()["skills"][FEATURE]["active_minutes"], 2 + 5 + 1, places=3)


class Agents(UsageCase):
    def test_runs_tokens_and_minutes(self):
        self.t.opus_prices()
        u = usage(inp=10, out=1000, read=5000)
        self.t.subagent("p", "s1", "a1", "devteam:test-guardian", "Mode: PRE.", [(ts(30), u), (ts(20), u)])
        self.t.subagent("p", "s1", "a2", "devteam:test-guardian", "Mode: POST.", [(ts(10), u), (ts(6), u), (ts(4), u)])
        row = self.count()["agents"]["devteam:test-guardian"]
        self.assertEqual(row["runs"], 2)
        self.assertTokens(row["tokens"], 50, 0, 25000, 5000)
        self.assertAlmostEqual(row["tokens"]["usd"], 5 * cost(u), places=6)
        self.assertAlmostEqual(row["usd_median"], 2.5 * cost(u), places=6)
        self.assertAlmostEqual(row["minutes_total"], 16, places=3)
        self.assertAlmostEqual(row["minutes_median"], 8, places=3)

    def test_a_general_purpose_agent_told_to_read_refuter_md_is_the_refuter(self):
        u = usage(out=10)
        self.t.subagent("p", "s1", "a1", "general-purpose",
                        "Read C:\\Repo\\agents\\refuter.md and act exactly as that agent.", [(ts(9), u)])
        self.t.subagent("p", "s1", "a2", "devteam:refuter", "Findings: 1.", [(ts(8), u)])
        self.t.subagent("p", "s1", "a3", "general-purpose", "Summarise the refute-pass spec.", [(ts(7), u)])
        agents = self.count()["agents"]
        self.assertEqual(agents["devteam:refuter"]["runs"], 2)
        self.assertEqual(agents["general-purpose"]["runs"], 1, "only the one that does not read refuter.md")


class Hooks(UsageCase):
    MG = MG

    def test_outcomes_and_durations(self):
        for ms in (100, 200, 300, 400, 500, 600, 700, 800, 900, 1000):
            self.t.hook("p", "s1", ts(5), "hook_success", self.MG, ms, stdout="{}")
        self.t.hook("p", "s1", ts(5), "hook_cancelled", self.MG, 10900)
        self.t.hook("p", "s1", ts(5), "hook_non_blocking_error", self.MG, 50)
        self.t.hook("p", "s1", ts(5), "hook_blocking_error", self.MG)
        row = self.count()["hooks_logged"]["money-gate.sh"]
        self.assertEqual((row["success"], row["cancelled"], row["error"]), (10, 1, 2))
        self.assertEqual(row["ms_max"], 10900)
        self.assertEqual(row["ms_median"], 550, "median of all 12 logged durations")
        self.assertEqual(row["ms_p90"], 1000, "nearest-rank: the 11th of 12 sorted durations")

    def test_markdown_says_silent_runs_are_not_logged(self):
        self.t.hook("p", "s1", ts(5), "hook_success", self.MG, 80)
        code, out, err = run(["count", "--root", self.t.root, "--now", NOW])
        self.assertEqual(code, 0, err)
        self.assertIn("money-gate.sh", out)
        self.assertRegex(out.lower(), r"silent runs? (are|is) not logged")


class Activity(UsageCase):
    def test_only_typed_prompts_count(self):
        self.t.prompt("p", "s1", "Add CSV export", ts(9))
        self.t.prompt("p", "s1", [{"type": "text", "text": "And a header row"}], ts(8))
        self.t.prompt("p", "s1", [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}], ts(7))
        self.t.prompt("p", "s1", "<task-notification>done</task-notification>", ts(6))
        self.t.prompt("p", "s1", "<command-name>/model</command-name>", ts(5))
        self.t.prompt("p", "s1", "Caveat: injected", ts(4), isMeta=True)
        self.t.prompt("p", "s1", "summary", ts(3), isCompactSummary=True)
        self.assertEqual(self.count()["activity"]["prompts"], 2)

    def test_prompts_in_subagent_files_do_not_count(self):
        self.t.subagent("p", "s1", "a1", "Explore", "Find the config loader.", [(ts(9), usage())])
        self.t.prompt("p", "s1", "Real prompt", ts(8))
        self.assertEqual(self.count()["activity"]["prompts"], 1)

    def test_sessions_projects_and_tool_calls(self):
        self.t.prompt("p1", "s1", "a", ts(9), cwd="C:\\Repo\\one")
        self.t.prompt("p2", "s2", "b", ts(8), cwd="c:/repo/ONE/.claude/worktrees/x")
        self.t.prompt("p3", "s3", "c", ts(7), cwd="C:\\Repo\\two")
        blocks = [self.t.tool_use("Bash", command="ls"), self.t.tool_use("Bash", command="pwd"),
                  self.t.tool_use("Edit", file_path="a", old_string="x", new_string="y")]
        self.t.assistant("p1", "s1", ts(6), usage(), blocks)
        act = self.count()["activity"]
        self.assertEqual((act["sessions"], act["projects"]), (3, 2))
        self.assertEqual(act["tool_calls"], {"Bash": 2, "Edit": 1})


class Prices(UsageCase):
    def test_prices_are_solved_from_cost_state(self):
        self.t.opus_prices()
        got = self.count()["prices"]["claude-opus-5-5"]
        for key, want in OPUS.items():
            self.assertAlmostEqual(got[key], want, places=4, msg=key)

    def test_too_few_records_leave_a_model_unpriced(self):
        self.t.opus_prices(n=4)
        self.t.assistant("p", "s1", ts(5), usage(out=1000), skill=FEATURE)
        snap = self.count()
        self.assertNotIn("claude-opus-5-5", snap["prices"])
        self.assertIn("claude-opus-5-5", snap["unpriced_models"])
        self.assertEqual(snap["skills"][FEATURE]["main"]["output"], 1000, "tokens are still counted")
        self.assertEqual(snap["skills"][FEATURE]["main"]["usd"], 0, "no guessed dollars")

    def test_a_bad_fit_leaves_a_model_unpriced(self):
        for i in range(8):
            u = usage(inp=100 * (i + 1), out=50 * (i + 3) ** 2, read=1000 * i, w1h=10 * i)
            self.t.cost_state("p", "c%d" % i, "claude-haiku-5-5", u, usd=(0.5 if i % 2 else 0.01))
        snap = self.count()
        self.assertNotIn("claude-haiku-5-5", snap["prices"])
        self.assertIn("claude-haiku-5-5", snap["unpriced_models"])

    def test_a_column_no_record_uses_is_priced_null(self):
        for i in range(6):
            u = usage(inp=100 + 37 * i, out=500 + 91 * i * i, read=10000 + 777 * ((i * i * i) % 7), w5=200 * (i % 3) + 50 * i)
            self.t.cost_state("p", "c%d" % i, "claude-sonnet-5-5", u, prices=SONNET)
        u = usage(inp=1000, out=100, w5=10, w1h=999999)
        self.t.assistant("p", "s1", ts(5), u, skill=FEATURE, model="claude-sonnet-5-5")
        snap = self.count()
        got = snap["prices"]["claude-sonnet-5-5"]
        self.assertIsNone(got["cache_write_1h"])
        for key in ("input", "output", "cache_read", "cache_write_5m"):
            self.assertAlmostEqual(got[key], SONNET[key], places=4, msg=key)
        want = (1000 * 2.0 + 100 * 10.0 + 10 * 2.5) / 1e6
        self.assertAlmostEqual(snap["skills"][FEATURE]["main"]["usd"], want, places=6)

    def test_five_records_are_enough(self):
        self.t.opus_prices(n=5)
        self.assertIn("claude-opus-5-5", self.count()["prices"])

    def test_a_collinear_fit_leaves_the_model_unpriced_without_crashing(self):
        for i in range(6):
            u = usage(inp=100 * (i + 1), out=500 + 91 * i * i, read=10000 * (i + 1), w5=7 * i * i, w1h=3 + i)
            self.t.cost_state("p", "c%d" % i, "claude-opus-5-5", u)
        snap = self.count()
        self.assertNotIn("claude-opus-5-5", snap["prices"])
        self.assertIn("claude-opus-5-5", snap["unpriced_models"])
