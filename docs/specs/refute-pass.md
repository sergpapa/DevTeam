# Refute pass: every review finding is challenged before it is acted on

## Why
`/feature` Stage 5 tells the main session to fix confirmed findings and push back on wrong ones. But the main session wrote the code, and nothing makes it check a finding before acting. `/code-review` at medium effort runs no verify pass ("dedup only, no verify"), so its findings arrive unchecked. In slice 5, 1 of 7 findings rested on a claim about `parallel.md` that a read would have corrected, and it was only caught while writing the slice record. A fresh agent whose job is to refute each finding catches wrong findings before they become code, and names the one fact that settles an uncertain one.

## Decisions (user, 2026-12-03)
- **Form:** a new agent, `agents/refuter.md`, read-only (Read, Glob, Grep, Bash), model sonnet. `/feature` launches it.
- **Scope:** every `/code-review` and test-guardian POST finding, any severity. design-reviewer findings stay out, because they are visual judgments a code-reading agent cannot refute.
- **Batching:** one refuter per slice, judging each finding on its own.
- **needs-validation:** the main session gathers the named fact itself and settles the finding. It asks the user only when the missing fact is the user's intent.

## Acceptance criteria
1. **The agent exists.** `agents/refuter.md` has frontmatter `name: refuter`, a description saying when to use it, `tools: Read, Glob, Grep, Bash` (no Edit, Write, or web tools), and `model: sonnet`.
2. **Its stance is to refute.** The body says it starts from the assumption that each finding is wrong and tries to show that, by reading the cited code and tracing or running the failure scenario. It judges the claim against the code, not the reviewer's confidence.
3. **Three verdicts, one per finding.** Every finding ends as exactly one of:
   - `confirmed`: the failure scenario happens, shown by command output or a traced code path with `file:line`;
   - `needs-validation`: names the one missing fact and the command or read that would settle it;
   - `rejected`: says why the scenario cannot happen, with `file:line` evidence.
   An entry with no evidence is not allowed.
4. **Read-only and clean.** The agent never edits a file and never runs `git checkout`, `restore`, `stash`, or `reset`. It confirms `git status` is unchanged when it finishes.
5. **Report shape.** One entry per finding, in the order given, verdict first, then evidence. It ends with the counts per verdict. The same voice paragraph as the other agents.
6. **Stage 5 launches it.** `skills/feature/SKILL.md` Stage 5 says: when `/code-review` or test-guardian POST returns findings, launch the refuter once with all of them. design-reviewer findings are not sent. With zero findings, no refuter runs.
7. **The brief strips labels.** Each finding goes to the refuter as its claim, its failure scenario, and its `file:line`, without the reviewer's severity or confidence, so the refuter judges the claim and not the label.
8. **What each verdict does.** Stage 5 says: a `confirmed` finding is fixed (test-first when the fix changes behavior). A `rejected` finding is recorded as a refusal in the slice record with the refuter's reason. A `needs-validation` finding is settled by the main session gathering the named fact, and it asks the user only when that fact is the user's intent. The main session may overrule a `rejected` verdict only with evidence it records in the slice record.
9. **Final report.** The "Final report" section names the refute verdict counts.
10. **Docs.** README's agent table has a `refuter` row. The `/feature` row's pipeline names the refute step. The review-depth bullet says Stage 5 findings are refuted before they are acted on.
11. **Pinned.** `tests/test_refute_contract.py` fails if any of criteria 1 to 10 is removed. Existing self-tests (frontmatter, name matches file, encoding) cover the new agent file.

## Test seam
The agent and skill text, read by the pin helpers in `tests/test_retro_contract.py` (`assertRule` rejects reversed sentences; `assertProhibition` pins "never" rules). The frontmatter is checked by parsing it.

## Scope fence
- No hook or Stop-hook enforcement. Slice 8 owns that.
- No eval case. Slice 11 owns evals.
- `/code-review` itself is a built-in and is not changed.
- `CLAUDE.template.md` is not edited (slice 9 trims it).
- No skill description is edited, so the router and eval baselines stay valid.

## Assumptions (proposed defaults, not asked)
- The refuter runs after all Stage 5 reviewers return, not in parallel with them, because it needs their findings.
- A finding the main session settles from `needs-validation` is recorded with the fact it gathered, in the slice record.
- In the `/code-review` ReportFindings re-report, `rejected` maps to `no_change_needed`.

## Slice record
- 2026-12-03, test-guardian PRE round 1: FAIL, 11 findings. The worst: the "once" pin passed "launch the refuter once per finding", the batching the user rejected. Five `assertRule` pins passed a sentence reversed by "not" or "without", which that helper allows by design. Others: the brief pin let "confidence" stay in the brief, "note" satisfied "not" with no word boundary, the needs-validation pin did not say who gathers, the final-report pin needed no counts, and the verdict set was closed only in one section. Fixed: rules that never need a negation use `assertPositiveRule`; paired silent guards for per-finding launch, labels in the brief, other verdict names, and dropped rejections; a closed verdict set across the Verdicts section, the Report section and Stage 5.
- 2026-12-03, test-guardian PRE round 2: PASS. 3 low residuals closed before the red commit: the per-finding guard also catches "for each/every finding", every Stage 5 sentence naming the labels must be the stripping rule, and no Stage 5 sentence may drop a `rejected` finding. Red: 38 tests, 34 fail; the 4 passing are silent guards paired with failing positive tests. Collected-test count at red for the whole suite: 369.
- 2026-12-03, green: test code needed one change first. `Pins.assertPositiveRule` returned None, so `test_rejected_is_recorded_as_a_refusal_with_the_reason` crashed with `TypeError` whatever the skill said. With user approval, the helper now returns the sentence (its own commit). Then 369 of 369 self-tests, 237 of 237 money-gate cases, and `claude plugin validate .` passed. Green committed before Stage 4, per the rule slice 5 added.
- 2026-12-03, Stage 5: the marker grep found nothing. The test files moved after red (the helper fix), so POST ran: PASS, 369 tests at red and at green, with one note that duplicated a /code-review finding. /code-review (medium): 1 important, 3 nits.
- 2026-12-03, refute pass (Stage 4 end-to-end check). The installed plugin is 2.4.0, so the new agent is not registered in this session. A sonnet subagent was told to follow `agents/refuter.md` exactly, with the 4 findings sent as claim, failure scenario and `file:line` only. Result: confirmed 4, needs-validation 0, rejected 0, each with `file:line` evidence, and `git status` unchanged. All 4 fixed test-first: scratch scripts go in a temp directory outside the repo and are deleted; the plugin and marketplace descriptions name the refuter; a `rejected` finding is re-reported as `no_change_needed`; a settled `needs-validation` finding follows the verdict it reaches. The run also showed a fifth problem. On finding 3 the refuter wrote "rejected" first and corrected itself to confirmed partway through, because "verdict first" in the report shape pushed it to commit before the evidence was in. The agent now settles each verdict after the evidence, though the report still writes it first. Final suite: 374 of 374.
- 2026-12-03, retro check: prose pins accepting a reversed sentence recurred (slices 3, 5, 6). Proposed: `assertRule` rejects every negation word outside code spans unless the pin names it with `allow=` (dry run: 10 of 160 pins need one). Not applied now, by user decision. The pattern is noted: if a reversed-sentence pin turns up as a finding again (from test-guardian, /code-review, or the refuter), that recurrence is enough to apply this fix, without re-arguing the bar.
