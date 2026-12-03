# Routing hint: a free hook that names the DevTeam skill a prompt calls for

## Why
The model picks a skill by reading skill descriptions, and it misses some. The 30-day count on 2026-11-20 shows `/retro`, `/adopt` and `/edge` at 0 calls, and the router table carries a known miss ("We need CSV export on the reports page." does not route to `feature`). A hook on `UserPromptSubmit` can read the prompt before the model does and add one line naming the skill. It costs no model call and a few milliseconds of `sh`. A wrong hint misroutes a session, while silence costs nothing because the model still routes from the descriptions. So the hook is built for precision first.

## Decisions (user, 2026-12-03)
- **Matcher:** a curated table of trigger phrases per skill, matched case-insensitively in `sh`/`awk` like the other hooks. No ranking over descriptions: slice 2 found a word matcher cannot tell prompts that call no skill apart.
- **Repeat:** each skill is hinted at most once per session, tracked in a small state file keyed by session id.
- **Bar:** precision first. Zero wrong hints on the router table and on a new should-stay-quiet table, and the right hint on at least 60% of the router table.
- **Form:** one line naming one skill, the first match, and the phrase that matched.

## Acceptance criteria
1. **The hook exists and is registered.** `hooks/route-hint.sh` is tracked as executable (`100755`). `hooks/hooks.json` registers it under `UserPromptSubmit` with a timeout, next to `peers.sh`.
2. **The phrase table.** `hooks/route-hint.tsv` holds one row per trigger: a skill name and a lowercase ERE. Row order is priority, and the first row that matches wins; `#` rows and blank rows are skipped. Every skill named exists under `skills/`, and every pattern is valid POSIX ERE (checked with `grep -E`). The hook finds the table next to itself.
3. **Output on a match.** Exactly one line on stdout, starting `DevTeam hint:`, naming the skill as `/devteam:<skill>`, and quoting the text from the prompt that matched. The line says to use the skill if it fits and to ignore the line if not. Exit code 0.
4. **Accuracy on the router table.** For each row of `tests/router/cases.tsv`, the hook is either silent or names a skill in the row's expected set. No row gets a wrong skill. At least 21 of the 35 rows (60%) get the right skill. The same holds on `tests/router/heldout.tsv`, 20 prompts written before the phrase table so it cannot be tuned to them: no wrong skill, and the right one on at least 10.
5. **Silence on prompts that call no skill.** A new `tests/router/quiet.tsv` holds at least 35 prompts that call for no DevTeam skill. They include everyday coding requests ("Rename getUser to fetchUser"), questions ("What does this regex do?"), and mid-pipeline replies ("yes", "go ahead", "Yes, fix 1", "fix it"). It also holds near-miss traps that use a skill's word innocently ("Handle the edge cases", "Turn on debug logging", "What is a retro?"). The hook is silent on every one.
6. **Once per skill per session.** The same prompt in the same session is hinted the first time and silent the second. A different session id is hinted again. A different skill in the same session is hinted.
7. **Quiet rules.** Silent when the prompt starts with `/` (after leading spaces), because the user already chose a command. Silent when `DEVTEAM_ROUTE_HINT=off`. Each is paired with the same prompt hinted without the rule.
8. **Hostile input.** Empty stdin, text that is not JSON, JSON with no `prompt`, and a prompt holding escaped quotes, `\n`, a backslash or `é` all exit 0 with no stderr. Escaped text is matched as the user typed it. A session id holding `..`, `/`, or a space writes no state outside the hook's state directory: the hook then hints without recording.
9. **Docs.** README's hook table gets a `route-hint` row, and its opening count says four hooks.
10. **Pinned.** `tests/test_route_hint.py` fails if any of criteria 1 to 9 breaks. Existing self-tests and the money-gate suite still pass.

## Test seam
The hook as Claude Code runs it: a JSON payload on stdin of `sh hooks/route-hint.sh`, with stdout, stderr and the exit code checked. The state directory is set through `DEVTEAM_ROUTE_HINT_DIR` so tests never touch the real temp directory.

## Scope fence
- No model call, no network, no ranking over descriptions.
- No skill description is edited, so the router self-test and the eval baseline stay valid.
- No change to `peers.sh`. The new hook is a separate script.
- No eval case. Slice 11 owns evals.
- No clean-up of old state files beyond what the OS temp directory does.

## Assumptions (proposed defaults, not asked)
- State lives in `$DEVTEAM_ROUTE_HINT_DIR`, else `$XDG_CACHE_HOME/devteam/route-hint`, else `$HOME/.cache/devteam/route-hint` when `HOME` is an existing directory, as `<session_id>`, one skill name per line. A record that is a symlink is never written. (Changed after /code-review: the first default was a shared temp dir.)
- A missing or invalid session id still gets a hint, just not recorded.
- Prompts are lowercased in ASCII only; non-ASCII letters match as typed.
- Speed is measured and recorded, not pinned in a test, because timing tests on Windows are flaky.

## Slice record
- 2026-12-03, test-guardian PRE round 1: FAIL, 12 findings. The worst: every positive prompt came from the router table, so a hook that looked those 35 prompts up would pass. The quiet table had no near-miss traps. A hook that grepped the whole payload instead of the `prompt` field would pass. Nothing showed that a silent prompt leaves the once-per-skill slot unused. Fixed: a shared harness (`tests/routehint/harness.py`) and two modules. The matching rules are tested on a synthetic table beside a copy of the hook. 20 held-out positives were written before any phrase table, and 14 near-miss traps added. Field confusion, the JSON shapes Claude Code may send, state inspection, same-session silent prompts, hostile and missing session ids, an unwritable state dir, and patterns validated as portable ERE are all covered.
- 2026-12-03, test-guardian PRE round 2: PASS. 4 of 5 residuals closed before the red commit: the tautological NUL test now asserts the hint, intervals and bracket classes run in the hook itself, a nested `prompt` key before the real one is ignored, and `é` inside the matched text is quoted as typed. A UUID-shaped session id must be recorded. Not taken: the quote is checked as a substring of the prompt in the accuracy loops rather than as the exact match. The synthetic table already pins the exact quote. Red: 40 tests, 39 fail; the 1 passing checks the quiet table's size (data). Collected-test count at red for the whole suite: 414.
