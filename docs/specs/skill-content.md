# Skill content: terms, failing loops, rationalizations, characterization, POST suppressions, test seams

## Why
The 2026-11-20 comparison found six content gaps in the skills that earlier slices did not touch. Specs and tests drift in vocabulary because no stage keeps a glossary. `/debug` says "get a repro" but never asks for a loop you can re-run in seconds, so hypotheses get tested by reading code. Nothing names the moment a correct-looking fix changes nothing because another layer wins. `/tdd` and `/debug` state rules but not the excuses that break them. Legacy code gets no evidence strategy beyond one line in `/adopt`. test-guardian POST checks the test diff only, so a `@ts-ignore` or `# noqa` added to an implementation file goes unaudited, and Stage 5 skips POST whenever the test files did not move.

## Decisions (user, 2026-12-03)
- **Layer-ordering trap** means the override layer: a fix to the line that looks responsible has no effect because a layer that runs before or after it wins (middleware order, config precedence, CSS cascade, a cache in front, a later hook).
- **Characterization tests** replace "seen to fail" with a sabotage check: break the pinned behavior in the code, watch the test fail, revert.
- **Stage 5 POST skip rule widens:** POST runs when test files changed, or when added lines outside Markdown carry a suppression or skip marker.
- **Terms flow:** `/feature` Stage 0 reads the brief's Terms and appends any new domain term the slice introduces.

## Acceptance criteria
1. **The brief has Terms.** `skills/discover/SKILL.md`'s brief template has a `## Terms` section: one line per domain term with its meaning and the synonyms not to use for it. Stage 3's prose says later stages name things with these terms.
2. **/adopt reconstructs Terms.** `skills/adopt/SKILL.md` Stage 3 says the reconstructed brief's Terms come from the code's identifiers and the owner's interview, and flags each place where the code and the owner use different words for one thing.
3. **/feature Stage 0 uses and extends Terms.** `skills/feature/SKILL.md` Stage 0 says criteria, the spec, and test names use the terms from `docs/brief.md`'s Terms section, and a new domain term the slice introduces is appended to that section.
4. **Per-slice test seam is a Stage 0 default.** Stage 0 says the spec names the slice's test seam (the boundary the tests drive: a public function, an HTTP route, a CLI command, a rendered screen). The default is the outermost seam a real caller uses that runs in-process. When that seam needs the network or a browser, the default is the nearest in-process seam plus one end-to-end check in Stage 4.
5. **/debug is built around a failing loop.** Phase 1 of `skills/debug/SKILL.md` is headed for the loop. It asks for one command that runs in seconds and fails while the bug is present, before any hypothesis. Every hypothesis is tested by running that loop, not by reading code. For an intermittent bug the loop runs many times and reports a failure count. Phase 4 turns the loop into the regression test.
6. **/debug names the layer-ordering trap.** Phase 2 says: when a fix to the line that looks responsible has no effect, stop editing it and find the layer that runs before or after it and wins. It names middleware order, config precedence, the CSS cascade, and a cache in front as examples.
7. **Rationalization tables.** `skills/tdd/SKILL.md` and `skills/debug/SKILL.md` each have a `## Rationalizations` section holding a two-column Markdown table (excuse, reality) of at least 5 rows. /tdd's rows cover: too simple to test; tests after the code; adjusting a test that looks wrong; a test that already passes; mocking to go faster. /debug's rows cover: seeing the bug and fixing it without a repro; adding a guard or retry when it won't reproduce; one passing run of an intermittent bug; a longer timeout; while-I'm-here fixes.
8. **/tdd has a characterization-first strategy.** A section in `skills/tdd/SKILL.md` says: before changing code that has no tests, write characterization tests that pin what it does today, at the outermost seam that is cheap to drive. Behavior that looks wrong is pinned as it is and recorded, not fixed. Characterization tests pass on first run, so the red rule's proof is the sabotage check: break the pinned behavior, see the test fail, revert. Changing a pinned behavior later is its own step, with the user's approval, because it edits a test.
9. **/adopt uses it.** `skills/adopt/SKILL.md` Milestone 0's characterization tests follow `/tdd`'s characterization-first strategy, sabotage check included.
10. **test-guardian POST audits suppressions, skips, and deleted tests.** POST mode in `agents/test-guardian.md` diffs the whole slice from the red commit, not just test files, and reports as critical each of: an added suppression (`@ts-ignore`, `@ts-expect-error`, `eslint-disable`, `# noqa`, `# type: ignore`, `pragma: no cover`, `istanbul ignore`); an added skip (`.skip(`, `xit(`, `@pytest.mark.skip`, `xfail`, `unittest.skip`, `@Disabled`, `t.Skip`); a deleted test file; a lower collected-test count than at the red commit. A finding is downgraded only when the spec or a recorded user approval covers it.
11. **Stage 5 runs POST on a marker hit.** `skills/feature/SKILL.md` Stage 5 runs POST when the test files changed, or when a grep of added lines in `git diff <red-commit> HEAD`, excluding Markdown, finds a suppression or skip marker. It gives the command. The command prints the matching added lines, so empty output means no hit. It ignores diff headers (a file named `xfail_helpers.py` is no hit), unchanged context lines, removed lines, `exit(` calls, and every `*.md` file. It works whatever the user's `color.ui` and `diff.noprefix` settings are. A generic `.skip(` call such as `stream.skip(5)` is an accepted false positive: it only makes POST run.
12. **Pinned.** `tests/test_skill_content_contract.py` fails if any of criteria 1 to 11 is removed. Existing self-tests (frontmatter, 20 KB cap, encoding, router) still pass.
13. **Docs.** README rows for `/debug`, `/tdd`, `/discover` and test-guardian mention what changed. The Stage 5 line in README's review-depth bullet names the marker trigger.

## Test seam
The skill text. Tests read the Markdown files and pin each rule as one sentence holding all its parts, with the helpers in `tests/test_retro_contract.py`. A negation check guards any pin a negated sentence would still pass.

## Scope fence
- No skill or agent description is edited, so the router baseline and eval baseline stay valid.
- No eval case is written or run. Slice 11 owns evals.
- No hook. Slice 8 owns enforcement.
- `CLAUDE.template.md` is not edited. Slice 9 trims it.
- `/project` is not edited; it reaches the new content through `/discover` and `/feature`.

## Assumptions (proposed defaults, not asked)
- Rationalization tables use two columns, "Excuse" and "Reality", in the style of the comparison's source repos.
- The Stage 5 grep excludes `*.md`, so skill and doc text that names a marker does not trigger POST.
- Each marker list in test-guardian sits inline in the one sentence that calls the category critical, because the pins read a rule as one sentence and a bulleted list splits it.
- The append rule applies only when `docs/brief.md` exists. A repo without one is not asked to grow a brief from `/feature`.

## Slice record
- 2026-12-03, test-guardian PRE round 1: FAIL, 8 findings. The widened Stage 5 rule did not pin that the "test files changed" trigger survives. "Critical" was not tied to deleted test files or the count drop, and markers only had to appear somewhere in the POST section. `assertRule` checks no negation, so reversed sentences passed 4 pins. The grep cases missed diff headers, context lines, `exit(` and Markdown outside `docs/`. One row of a rationalization table could satisfy all five required excuses. Fixed: a firm-rule check (no reversing word outside code spans), per-category critical sentences with their markers inline, distinct-row matching, 7 more grep cases, and scratch repos with `color.ui=always` and `diff.noprefix=true`. A naive grep command failed 6 of the new no-hit cases, which shows they discriminate.
- 2026-12-03, test-guardian PRE round 2: PASS, with 2 gaps closed before the red commit: "not critical" now fails the critical pins, and an added `++count;  // @ts-ignore` line must be a hit. A heredoc edit wrote backspaces where `\b` was meant on one line; found by `repr` and replaced through `chr()`.
