# DevTeam roadmap

## Current state
2026-12-03. Plugin 2.4.0 is on `main`. Two branches wait for review, both local only: no merge, no push, no version bump.
- `feat/parallel-sessions` holds slice 14.
- `feat/skill-content` holds slice 5 and is stacked on `feat/parallel-sessions`, because both change `/feature` and `/tdd`. Merging `feat/skill-content` brings slice 14 with it.

M1 slices 1-5 and 14 are done.

Pending that needs the user:
- Review both branches, then merge them, bump the version, and reinstall the plugin. Restart Claude Code so the `peers` hook loads. Re-copy `CLAUDE.template.md` into `~/.claude/CLAUDE.md`, because criterion 15 changed its parallelism section.
- First live test of parallel sessions: open two sessions on one project and ask each for a different roadmap item. Watch for the `DevTeam peer:` line, the claim, the move to worktrees, the messages, and the locked merge. Check that the `SessionEnd` hook removes the record when a session closes. None of these have run in a real session yet. The end-to-end check ran as shell commands on a scratch repo.
- Unchanged from before: the first live config-guard and money-gate prompts, and the first live `/feature` Stage 7, are still unobserved. The slice 11 eval re-run still needs a cost approval.

- Slice 5's new rules have not run in a real session yet: the Terms section, the `/debug` failing loop, characterization with a sabotage check, the Stage 5 marker grep, and the green commit before review.

Next action: slice 6 (refute pass).

## M1 — Close the gaps found in the 12-repo comparison
Source: the 2026-11-20 comparison of DevTeam against 12 agent/skill repos (superpowers, mattpocock/skills, compound-engineering, ECC, gstack, wshobson/agents, anthropics/skills, addyosmani/agent-skills, taste-skill, cloudflare/security-audit-skill, caveman, Claude-BugHunter). The user approved every slice below.

- [x] 1. **Money-gate precision.** CI rule fires only on writes; per-segment matching; paid-API rule only on network calls; every prompt names the command, what it does, and the cost class; local regression suite including the four 2026-11-20 false positives.
- [x] 2. **Plugin self-tests.** Strict frontmatter parse, name matches directory, "Use when" trigger present, 20 KB skill-size cap, double-encoding detector, free trigger-router test over the skill descriptions (no model calls).
- [x] 3. **Retro that runs.** `/feature` ends with a retro check (one line when nothing recurred); retro adopts the durable-lesson bar and the cheapest-form ladder (test or hook before prose).
- [x] 4. **Config-protection hook.** Ask (never block, by user decision) before edits to existing lint, formatter, type-checker, test-runner and git-hook config and before `--no-verify` / hooks-path bypasses.
- [x] 5. **Skill content.** Terms section in `docs/brief.md` used by later stages; `/debug` built around a failing loop, plus the layer-ordering trap; rationalization tables in `/tdd` and `/debug`; characterization-first evidence strategy for legacy code in `/tdd` and `/adopt`; test-guardian POST checks for new suppressions, skips, and deleted tests; per-slice test seams as a Stage 0 default.
- [ ] 6. **Refute pass.** `/feature` Stage 5 review findings go to a fresh agent briefed to refute them; each ends confirmed, needs-validation (names the missing fact), or rejected.
- [ ] 7. **Routing hint hook.** UserPromptSubmit keyword match that names the DevTeam skill a prompt calls for; no model call.
- [ ] 8. **Stop-hook contract.** A `/feature` slice cannot end without test-guardian PRE and red-test evidence, unless the user waives it.
- [ ] 9. **Always-on context trim.** Cut `CLAUDE.template.md` (1,860 words) by moving detail into the skills that use it.
- [ ] 10. **Free measurement.** Committed transcript-counting script (per machine), skill value ledger, check of the real `/debug` and `/hygiene` runs.
- [ ] 11. **Eval cases.** Sharpen debug, hygiene and retro so the base model fails them; should-stay-quiet pairs; Plain-style case with a control prompt and fidelity checks; a `/project` case; a script that flags Δ=0 cases. Writing is free; running needs approval.
- [ ] 12. **Browser design gate for `/edge`** (taste, L). Comparison item #29.
- [ ] 13. **Copy-lint script for `/edge`** (taste, M). Comparison item #30.
- [x] 14. **Parallel sessions** (built before slice 5, by user decision 2026-12-03). Two user-opened sessions on one project find each other through a per-clone registry in the git common dir, claim slices atomically, decide parallel or advise against (user can override), work in separate worktrees, merge one at a time under a lock, and prune their own leftovers. Spec: `docs/specs/parallel-sessions.md`.

Deferred, with reasons recorded in the comparison: autonomous plan executor (needs an ADR, ~15x tokens).

Slices 12 and 13 were first deferred because `/edge` showed 0 calls in the 2026-10-21..2026-11-20 transcripts. That count covers one machine and one 30-day window. The user confirmed on 2026-11-20 that `/edge` is in regular use, so both slices are back in M1.

## Slice log
- 2026-11-20: roadmap created from the 12-repo comparison.
- 2026-11-20: slice 1 done. 237-case suite (`sh tests/money-gate.test.sh`), all passing; two /code-review rounds; one test expectation corrected with user approval; heredoc bodies recorded as a known limit. Ordinary commands now cost ~70–90 ms in the hook instead of 500–850 ms.
- 2026-11-20: slice 2 done. 102 tests in `python -m unittest discover -s tests` (stdlib only, about 8 s on Windows): strict frontmatter, name/dir, trigger phrase, 1,024-character and 20 KB caps, UTF-8/BOM/mojibake, and a BM25 router over 35 prompt rows (3 marked as expected misses). Five descriptions gained missing words, with user approval. The score threshold and `none` prompts were dropped, with user approval, because a word matcher cannot separate them. `claude plugin validate .` misses both the 2.0.3 colon and a name/dir mismatch; the new suite catches both.
- 2026-11-20: slice 3 done. `/feature` gains Stage 7, an inline retro check after the commit that prints one `Retro:` line when nothing clears the bar. `/retro` gains the durable-lesson bar and the cheapest-form ladder (test, local hook or lint gate, skill edit, CLAUDE.md line). 30 pins in `tests/test_retro_contract.py`; full suite 132 of 132. New eval `retro-prefers-check-over-prose`, written, not run. /code-review found 2 important defects (a failed rule was screened out by the bar; recurrence across slices was invisible), both fixed test-first; 3 findings declined with reasons in the spec.
- 2026-11-20: slice 3's retro check proposed one fix and the user approved it: the encoding self-check now flags control characters (C0 except tab, LF, CR, plus DEL), after two decoded backspaces got into slice 3's files. Released as 2.3.0.
- 2026-11-20: slice 4 done. `hooks/config-guard.sh` plus three `config-guard*.awk` files, registered beside the money gate. User decisions: ask, never deny; new config files pass; shared files (`package.json`, `pyproject.toml`, `setup.cfg`, `Cargo.toml`, `tsconfig`) ask only when their tool-config lines change; shell writes count. test-guardian PRE failed the first suite (19 findings), passed the second. Two /code-review rounds found 13 important defects (UTF-8 cut, quoted separators, redirects, SKIP/HUSKY forms, apostrophes in comments, and others), all fixed test-first. Suite: 151 of 151 self-tests, 237 of 237 money-gate cases. Ordinary calls add about 6 ms to `sh` start-up. Details: `docs/specs/config-guard.md`.
- 2026-12-03: slice 14 done (parallel sessions), on branch `feat/parallel-sessions`. It adds `hooks/devteam-session.sh` (register, claim, lock, prune), `hooks/peers.sh` with `peers-lib.sh` (presence line, heartbeat, peer guard, SessionEnd cleanup), the `/feature` Peers step with `skills/feature/parallel.md`, a `/hygiene` leftovers check, and the CLAUDE.template carve-out. User decisions: adaptive split, a worktree per session, each session merges under a lock, and cleanup is required. test-guardian PRE failed the first suite (1 critical, 16 gaps), and all were fixed. One /code-review round found 6 important defects and 3 nits, all fixed test-first, plus 1 finding rejected. Suite: 247 of 247 self-tests and 237 of 237 money-gate cases. The hook adds 2-7 ms. Details: `docs/specs/parallel-sessions.md`.
- 2026-12-03: slice 14 retro. test-guardian PRE failed the first suite in 5 of 5 M1 slices, for the same three kinds of gap each time. With user approval, `/tdd` gains "The self-check before PRE": pair every silent case with a case on the same setup that asserts the thing happens, race-test anything atomic, and feed it hostile input. Pinned by `tests/test_tdd_contract.py` (4 tests). Commit separate from the slice's.
- 2026-12-03: slice 5 done (skill content), on branch `feat/skill-content`, stacked on `feat/parallel-sessions`. `/discover` and `/adopt` write a Terms section in the brief; `/feature` Stage 0 uses and extends it and names each slice's test seam. `/debug` is rebuilt around a failing loop and names the layer-ordering trap. `/tdd` gains characterization-first with a sabotage check, which `/adopt` Milestone 0 uses. `/tdd` and `/debug` gain rationalization tables. test-guardian POST audits the whole slice for added suppressions, skips, focus markers, deleted test files and a lower test count, and `/feature` Stage 5 runs POST on a marker grep hit. User decisions: the override-layer meaning of the trap, the sabotage check, the widened POST trigger, and read-and-append Terms. test-guardian PRE failed the first suite (8 findings) and passed the second. /code-review found 2 important defects (POST silently skipped before a green commit existed; focus markers missed), both fixed test-first, plus 3 nits fixed and 2 declined. Suite: 323 of 323 self-tests and 237 of 237 money-gate cases. Details: `docs/specs/skill-content.md`.
