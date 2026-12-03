"""Pins the refute pass (docs/specs/refute-pass.md).

The refuter is an agent file plus a step in /feature Stage 5, so both are
prose. Rules are pinned as one sentence holding all their parts. A rule that
never needs a negation uses assertPositiveRule, which rejects never/not/no/
without; a rule that must say "never" uses assertProhibition. The frontmatter
is parsed, and the verdict vocabulary is read as a closed set wherever verdicts
are named, so a fourth verdict fails.
"""
import os
import re
import unittest

from test_retro_contract import Pins, ROOT, read, sections, section, sentences, sentence_with
from selfcheck.frontmatter import parse

VERDICTS = {"confirmed", "needs-validation", "rejected"}
TOKEN = r"`([a-z]+(?:-[a-z]+)*)`"


class RefuterAgent(Pins):
    """Criteria 1 to 5: the agent file."""

    def setUp(self):
        path = os.path.join(ROOT, "agents", "refuter.md")
        self.assertTrue(os.path.isfile(path), "agents/refuter.md is missing")
        self.text = read("agents", "refuter.md")
        self.fields, errors = parse(self.text)
        self.assertEqual(errors, [])
        self.body = re.sub(r"\A---.*?^---\s*$", "", self.text, count=1, flags=re.S | re.M)
        self.secs = sections(self.body)

    def test_frontmatter(self):
        self.assertEqual(self.fields.get("name"), "refuter")
        self.assertEqual(self.fields.get("model"), "sonnet")
        tools = {t.strip() for t in self.fields.get("tools", "").split(",")}
        self.assertEqual(tools, {"Read", "Glob", "Grep", "Bash"}, "read-only tools only")

    def test_description_says_when_to_use_it(self):
        description = self.fields.get("description", "")
        self.assertRegex(description, r"(?i)\bUse (when|whenever|after|for|in)\b")
        self.assertRegex(description, r"(?i)finding")

    def test_starts_from_the_assumption_that_each_finding_is_wrong(self):
        self.assertPositiveRule(self.body, "the stance is to refute", r"assum", r"each finding is wrong")

    def test_reads_the_code_and_traces_or_runs_the_failure_scenario(self):
        self.assertRule(self.body, "it checks the scenario against the code",
                        r"\b(read|cited)\b", r"\b(trac\w*|run\w*)\b", r"failure scenario")

    def test_judges_the_claim_not_the_confidence(self):
        self.assertRule(self.body, "it judges the claim, not the reviewer's confidence",
                        r"judges the claim", r"\bnot\b[^.]*confidence")

    def verdict_section(self):
        body = section(self.secs, r"^Verdicts$")
        self.assertTrue(body, "agents/refuter.md needs a '## Verdicts' section")
        return body

    def verdict_bullets(self):
        return re.findall(r"(?m)^\s*[-*]\s+(`[a-z-]+`.*)$", self.verdict_section())

    def test_verdict_vocabulary_is_exactly_three(self):
        items = [re.match(TOKEN, b).group(1) for b in self.verdict_bullets()]
        self.assertEqual(sorted(items), sorted(VERDICTS), "each verdict is defined once, and only these")
        tokens = set(re.findall(TOKEN, self.verdict_section()))
        self.assertLessEqual(tokens, VERDICTS, "no other verdict-like token in the Verdicts section")

    def test_every_verdict_bullet_carries_evidence_or_a_settling_step(self):
        for bullet in self.verdict_bullets():
            self.assertRegex(bullet, r"(file:line|command|read)", bullet)

    def test_confirmed_needs_shown_evidence_that_it_happens(self):
        self.assertPositiveRule(self.verdict_section(), "confirmed means the scenario was shown to happen",
                                r"`confirmed`", r"\bhappens\b", r"(command output|traced)", r"file:line")

    def test_needs_validation_names_the_missing_fact_and_how_to_settle_it(self):
        self.assertRule(self.verdict_section(), "needs-validation names the fact and the check",
                        r"`needs-validation`", r"names the (one )?missing fact", r"(command|read)", r"settle")

    def test_rejected_needs_evidence_the_scenario_cannot_happen(self):
        self.assertRule(self.verdict_section(), "rejected says why it cannot happen, with evidence",
                        r"`rejected`", r"cannot happen", r"file:line")

    def test_exactly_one_verdict_per_finding(self):
        self.assertPositiveRule(self.body, "each finding gets exactly one verdict",
                                r"each finding", r"exactly one", r"verdict")

    def test_an_entry_without_evidence_is_not_allowed(self):
        self.assertProhibition(self.body, "an entry with no evidence is not allowed",
                               r"evidence", r"\bentry\b", r"not allowed")

    def test_never_edits_a_file(self):
        self.assertProhibition(self.body, "the refuter never edits a file", r"\bnever edits?\b", r"\bfiles?\b")

    def test_never_moves_the_working_tree(self):
        self.assertProhibition(self.body, "no checkout, restore, stash or reset",
                               r"\bnever\b", r"git checkout", r"restore", r"stash", r"reset")

    def test_confirms_git_status_unchanged_when_it_finishes(self):
        self.assertRule(self.body, "it confirms git status is unchanged at the end",
                        r"git status", r"unchanged", r"when it finishes")

    def report(self):
        body = section(self.secs, r"^Report")
        self.assertTrue(body, "agents/refuter.md needs a Report section")
        return body

    def test_report_is_one_entry_per_finding_in_order(self):
        self.assertPositiveRule(self.report(), "one entry per finding, in the order given",
                                r"one entry per finding", r"in the order")

    def test_report_puts_the_verdict_first(self):
        self.assertPositiveRule(self.report(), "verdict first, then evidence", r"verdict first", r"then")

    def test_report_ends_with_counts_per_verdict(self):
        self.assertPositiveRule(self.report(), "it ends with counts per verdict", r"ends with", r"counts?", r"verdict")

    def test_report_has_the_voice_paragraph(self):
        self.assertRegex(self.report(), r"\*\*Voice\.\*\* Answer first")

    def test_no_other_verdict_is_named_in_the_report(self):
        for s in sentences(self.report()):
            if re.search(r"(?i)verdict", s):
                self.assertLessEqual(set(re.findall(TOKEN, s)), VERDICTS, s)


class FeatureStage5Refute(Pins):
    """Criteria 6 to 9: /feature launches the refuter and acts on its verdicts."""

    def setUp(self):
        secs = sections(read("skills", "feature", "SKILL.md"))
        self.stage5 = section(secs, r"^Stage 5\b")
        self.final = section(secs, r"^Final report")

    def test_all_code_review_and_post_findings_go_to_one_refuter_launch(self):
        self.assertPositiveRule(self.stage5, "all code-review and POST findings go to the refuter in one launch",
                                r"refuter", r"/code-review", r"(?-i:\bPOST\b)", r"\ball\b", r"\bonce\b")

    def test_no_sentence_launches_the_refuter_per_finding(self):
        self.assertIsNone(sentence_with(self.stage5, r"refuter", r"\b(per|for each|for every) (finding|reviewer)\b"))

    def test_refuter_runs_after_the_reviewers_return(self):
        self.assertPositiveRule(self.stage5, "the refuter runs after the reviewers, not with them",
                                r"refuter", r"\bafter\b", r"return")

    def test_zero_findings_means_no_refuter(self):
        self.assertRule(self.stage5, "no findings, no refuter", r"zero findings", r"no refuter runs")

    def test_design_reviewer_findings_are_not_sent(self):
        self.assertRule(self.stage5, "design-reviewer findings stay out", r"design-reviewer findings are not sent")

    def test_brief_carries_claim_scenario_location_without_labels(self):
        self.assertProhibition(self.stage5, "the brief carries claim, scenario, location, not labels",
                               r"claim", r"failure scenario", r"file:line",
                               r"\b(without|not)\b[^.]*severity[^.]*confidence")

    def test_no_sentence_sends_severity_or_confidence(self):
        for s in sentences(self.stage5):
            if re.search(r"(?i)(severity|confidence)", s) and re.search(r"(?i)refuter", s):
                self.assertRegex(s, r"(?i)\b(without|not)\b[^.]*severity[^.]*confidence",
                                 "only the stripping rule may name the labels: " + s)

    def test_no_sentence_drops_a_rejected_finding(self):
        for s in sentences(self.stage5):
            if "`rejected`" in s:
                self.assertNotRegex(s, r"(?i)\b(drop|discard|ignore)", "a rejection is recorded, never dropped: " + s)

    def test_confirmed_is_fixed_test_first(self):
        self.assertPositiveRule(self.stage5, "confirmed findings are fixed, test-first",
                                r"`confirmed`", r"\bis fixed\b", r"test-first")

    def test_rejected_is_recorded_as_a_refusal_with_the_reason(self):
        found = self.assertPositiveRule(self.stage5, "rejected findings become a recorded refusal",
                                        r"`rejected`", r"\brecorded\b", r"refusal", r"slice record", r"reason")
        self.assertNotRegex(found, r"(?i)\b(drop|discard)", "a rejection is recorded, never dropped")

    def test_needs_validation_is_settled_by_the_main_session_gathering_the_fact(self):
        self.assertPositiveRule(self.stage5, "the main session gathers the named fact itself",
                                r"`needs-validation`", r"main session", r"\bgather", r"\bfact\b")

    def test_user_is_asked_only_for_intent(self):
        self.assertPositiveRule(self.stage5, "the user is asked only when the fact is their intent",
                                r"asks the user only when", r"intent")

    def test_overruling_a_rejection_needs_recorded_evidence(self):
        self.assertPositiveRule(self.stage5, "overruling a rejection needs recorded evidence",
                                r"overrul", r"`rejected`", r"only with evidence", r"slice record")

    def test_no_other_verdict_is_named_in_stage_5(self):
        for s in sentences(self.stage5):
            if re.search(r"(?i)(verdict|refuter)", s):
                self.assertLessEqual(set(re.findall(TOKEN, s)) - {"design-reviewer", "test-guardian"}, VERDICTS, s)

    def test_final_report_names_the_refute_counts(self):
        self.assertPositiveRule(self.final, "the final report carries the refute verdict counts",
                                r"refut", r"\bcounts?\b", r"(confirmed|rejected|needs-validation)")


class ReviewFixes(Pins):
    """Slice 6 /code-review findings (all 4 confirmed by the refuter) and the verify observation."""

    def setUp(self):
        text = read("agents", "refuter.md")
        self.agent = re.sub(r"\A---.*?^---\s*$", "", text, count=1, flags=re.S | re.M)
        self.stage5 = section(sections(read("skills", "feature", "SKILL.md")), r"^Stage 5\b")

    def test_scratch_scripts_live_outside_the_repo_and_are_deleted(self):
        self.assertPositiveRule(self.agent, "scratch scripts go in a temp directory outside the repo",
                                r"script", r"temp", r"outside the repo", r"delete")

    def test_the_verdict_is_decided_after_the_evidence(self):
        self.assertPositiveRule(self.agent, "the verdict is settled after the evidence, though written first",
                                r"verdict", r"after the evidence")

    def test_plugin_descriptions_name_the_refuter(self):
        for path in [(".claude-plugin", "plugin.json"), (".claude-plugin", "marketplace.json")]:
            self.assertRegex(read(*path), r"design-reviewer[^\"]*refuter|refuter[^\"]*agents",
                             "/".join(path) + " must list the refuter agent")

    def test_rejected_maps_to_no_change_needed_in_the_re_report(self):
        self.assertPositiveRule(self.stage5, "a rejected finding is re-reported as no_change_needed",
                                r"`rejected`", r"no_change_needed")

    def test_a_settled_needs_validation_finding_follows_the_verdict_it_reaches(self):
        self.assertPositiveRule(self.stage5, "once the fact is in, handle it as confirmed or rejected",
                                r"once the fact", r"`confirmed`", r"`rejected`")


class Docs(Pins):
    """Criterion 10: README."""

    def setUp(self):
        self.readme = read("README.md")

    def test_agent_table_has_a_refuter_row(self):
        row = re.search(r"(?m)^\| `refuter` \| agent \| sonnet \|.*$", self.readme)
        self.assertIsNotNone(row, "README's agent table needs a refuter row")

    def test_feature_row_names_the_refute_step_after_review(self):
        row = re.search(r"(?m)^\| `/feature` \|.*$", self.readme)
        self.assertRegex(row.group(0), r"review → refute")

    def test_review_depth_bullet_says_findings_are_refuted_before_acting(self):
        bullet = re.search(r"(?m)^- Review depth scales.*$", self.readme)
        self.assertRegex(bullet.group(0), r"(?i)refuted before")


if __name__ == "__main__":
    unittest.main()
