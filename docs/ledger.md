# DevTeam value ledger

What each skill, agent and hook costs in real use, what evidence says it earns, and what to keep, trim, turn off or cut. Recommendations only: changes go through slice 9 with the user's approval.

**Source:** `docs/usage/pc1-2026-12-03.json`, 30 days to 2026-12-03 on this machine (pc1): 232 sessions, 17 projects, 940 typed prompts, 33,717 tool calls. Made with `python scripts/usage.py count --replay-route-hint --time-hooks --label pc1 --out docs/usage`. The second machine's snapshot is still missing, so `/edge` and `/adopt` have no data here.

**How to read the numbers:**
- Dollars are list prices, solved from Claude Code's own `cost-state` records (Opus 5.5: $4 input, $20 output, $0.20 cache read, $5 or $8 cache write per million tokens). On a subscription they show relative weight, not a bill. Total for the window: $2,674. DevTeam skill turns: $581 (22%). DevTeam agents: $79 (3%).
- A skill's cost covers every turn after it loads, until another skill loads. So `/hygiene` also carries the slice's closing docs and Stage 7, and `/feature` carries its whole pipeline. Treat skill dollars as upper bounds.
- Hook time is the median measured on this machine in a sandbox, times the events the hook runs on. Hooks run before the model's next step, so a 60 ms hook on a call that waits 5 to 10 s for the model costs about 1% of wall time.
- Calls per 30 days for a hook means the events it runs on.

## Skills

| skill | calls per 30 days | cost | evidence | verdict |
|---|---|---|---|---|
| `feature` | 115 | $482 per 30 days ($4.19 a call), 5,289 turns, 31 h active | Carries the whole pipeline; eval delta 1.0. Slices 5 and 14 grew it from 9.6 KB to 13.6 KB, about 1,000 tokens more per load. At $0.20 per million cached tokens over 5,289 turns plus 115 cache writes, that growth costs about $2 per 30 days, 0.4% of the skill's spend. | keep |
| `hygiene` | 45 | $39 per 30 days ($0.86 a call, upper bound) | 3 of 6 sampled runs made a real fix (file split at the 350-line cap, stale specs, CLAUDE.md); 1 confirmed clean; 2 carried only the closing docs. Eval delta 0. | keep |
| `adr` | 17 | $30 per 30 days ($1.80 a call) | 17 decisions recorded in 17 sessions; eval delta 0.5. | keep |
| `tdd` | 6 | $19 per 30 days | Called directly 6 times; its rules run inside every `/feature` Stage 2. Eval delta 1.0. | keep |
| `debug` | 4 | $8.30 per 30 days ($2.08 a call) | 4 of 4 runs followed the loop (see below). One reproduction proved a reported bug was not a bug, which stopped a wrong fix. Slice 5 grew it from 3.5 KB to 6.1 KB, which costs cents at 4 calls. Eval delta 0. | keep |
| `retro` | 5 | $2.30 per 30 days | Fires since slice 3 added the `/feature` Stage 7 check (0 calls in the 2026-11-20 count). | keep |
| `discover` | 1 | $0.60 per 30 days | Entry point for new products; eval delta 1.0. | keep |
| `project` | 1 | $0.10 per 30 days | Entry point for new systems; no eval case. | keep |
| `adopt` | 0 | $0 on this machine | No call in either 30-day count on pc1; eval delta 1.0. Needs pc2's snapshot before any judgment. | no data |
| `edge` | 0 | $0 on this machine | The user reports regular use on the other machine; pc2's snapshot will show it. | no data |

## Agents

| agent | calls per 30 days | cost | evidence | verdict |
|---|---|---|---|---|
| `test-guardian` | 199 | $65 per 30 days, $0.30 median a run, 1.5 min | PRE failed its first round in all 8 M1 slices built so far, this one included (15 findings here, 4 of them high), each time on gaps a wrong implementation would pass. | keep |
| `design-reviewer` | 46 | $8.50 per 30 days, $0.16 median a run | Runs only on UI slices; cheap per run. | keep |
| `refuter` | 5 | $1.20 per 30 days, $0.25 median a run, 0.8 min | Slices 6, 7 and 10: 15 findings judged, 12 confirmed, 1 partly confirmed, 1 needs-validation (settled by one scan), 1 rejected, plus 1 new defect found. Twice it answered outside its three verdicts. Costs about 6% of one `/feature` call. Re-check after 10 slices; cut it if it still rejects at most 1 in 10. | keep |
| `architect` | 2 | $5.20 per 30 days, $2.60 a run | Runs at project kickoff only. | keep |

## Hooks

| hook | calls per 30 days | cost | evidence | verdict |
|---|---|---|---|---|
| `route-hint.sh` | 940 | 104 s per 30 days (111 ms a prompt here; 194 ms in slice 7's measurement) | Replayed over all 940 real prompts: 1 hint (`retro`). The prompts before the 115 `/feature` calls are short continuations (asking for the next slice, or saying go ahead) or descriptions in the project's own terms, sometimes in Greek. No phrase table matches them, and the model routed all 115 without a hint. The table scored 35 of 35 on synthetic prompts that real use does not look like. | turn off |
| `peers.sh` | 27983 | 1,415 s per 30 days (50 to 58 ms a run); 991 s of it is the `PreToolUse` heartbeat on 19,974 Bash and PowerShell calls | 534 of 940 prompts (57%), in 194 of 232 sessions, came while another session was live on the same repository, so the overlap it handles is common. Not yet run live. The Bash heartbeat only keeps a long Bash-only turn from looking dead after 30 minutes; prompts and edits refresh it too. | trim |
| `money-gate.sh` | 26579 | 2,089 s per 30 days (78 to 79 ms a run) | 228 logged runs that asked or printed. 80 timeouts at 10 s: 74 on 2026-11-19, before slice 1's speed-up shipped, and 6 on other days. Enforces the hard money rule. | keep |
| `config-guard.sh` | 26579 | 1,368 s per 30 days (50 to 55 ms a run) | 3 logged asks in its 13 days live (shipped 2026-11-20). Cheap per call, and protects config edits that are hard to spot in review. | keep |

## What slices 5, 6, 7 and 14 did to cost

None of the four is installed yet (the plugin here is 2.4.0), so their cost is measured or projected, not observed.
- **Slice 5 (skill content), with slice 14's `/feature` lines:** about 11 KB more text in the files a slice loads (`/feature` +4.0 KB, `/tdd` +3.1 KB, `/debug` +2.5 KB, test-guardian +1.0 KB). At the measured call counts, that is under $5 per 30 days. Whether the new rules change behavior cannot be read from transcripts until they run. That needs live use, or slice 11's eval, which needs a cost approval.
- **Slice 6 (refuter):** about $0.25 a slice. Keep and re-check.
- **Slice 7 (route-hint):** about 0.1 to 0.2 s on every prompt for 1 hint in 940 prompts. This is the one clear overload: turn it off by default (`DEVTEAM_ROUTE_HINT=off`, or remove its `hooks.json` entry) in slice 9.
- **Slice 14 (peers):** sessions overlap on the same repository in 57% of prompts, so the problem is real. The hook costs about 24 minutes of hook time per 30 days on this machine, 70% of it the Bash heartbeat. Trim: drop `Bash|PowerShell` from its `PreToolUse` matcher, or rate-limit the process start, then measure again.

The verdict is that the plugin is not overloaded in tokens. DevTeam text costs cents per 30 days, and DevTeam turns are 22% of spend, most of it `/feature` doing the work itself. `code-review`, which `/feature` Stage 5 always runs, costs $153 per 30 days across 150 calls, the largest single cost after `/feature`. Overload shows up as hook time on every tool call (about 1.4 h per 30 days across 4 hooks) and as a hook that never fires.

## Real `/debug` and `/hygiene` runs

Read with `python scripts/usage.py runs devteam:debug` and `runs devteam:hygiene`, which list each session with its turns, cost, edits and test commands. The transcripts were then read by hand. Projects are lettered because this repository is public on push.

### `/debug`
All 4 runs in the window were read in full.
- 2026-11-05 (project A, 54 turns, $3.73): traced the code paths, found nothing by reading, then reproduced in a real browser on a dev server with seeded data. The reproduction showed the reported bug was not a bug: an earlier database query had skipped the column that explained the behavior. The run corrected the roadmap entry. Its later turns were feature work (5 red tests, then green) still attributed to `/debug`.
- 2026-11-06 (project A, 21 turns, $1.47): measured how often the defect hit, wrote a behavioral reproduction of a floating-point round trip, and saw 5 tests fail for the right reason. Then it fixed the code, confirmed the fix against the real database, and stopped before a deploy that needed the user's yes.
- 2026-11-11 (project B, 33 turns, $2.46): reproduced on one rendered frame, ruled out two other causes, prototyped the fix by hand, wrote 12 regression tests that all failed for the right reason, implemented, and ran the full suite.
- 2026-11-23 (project C, 13 turns, $0.65): read the failing path and a vendor SDK's source down to the exact cause, a credential format the SDK parsed wrongly. It made no edit and stopped for one value from the user.

Verdict: the skill's loop of reproduce, failing test, then fix ran in 3 of 4 runs. The fourth stopped correctly at a diagnosis. The eval's delta of 0 means the base model passes the eval's judge, not that real runs gain nothing. The non-bug on 2026-11-05 is the kind of wrong fix the skill exists to stop.

### `/hygiene`
45 runs in the window; 6 read across 6 projects.
- 2026-11-30 (project D): moved 55 lines out of an oversize test file into a new module, and corrected two stale specs.
- 2026-11-27 (project E): split a file over the cap; 70 tests and lint still pass after the split.
- 2026-11-23 (project A): updated the project's CLAUDE.md to match the change.
- 2026-11-25 (project B): checked and found nothing: no billable automation, no secrets, every file at or under 350 lines.
- 2026-11-03 (project F) and 2026-11-17 (project G): the attributed turns read were the slice's closing report and roadmap edits. The hygiene check itself left no visible finding.

Verdict: about half the runs fix something real, mostly the 350-line cap and stale docs. The rest cost under $1 each. Keep it. Slice 11 should give its eval a case the base model fails.

## Re-measuring
Run the same `count` command on each machine with its own label and commit the file. Then `python scripts/usage.py report docs/usage/*.json` prints the merged tables. Re-check after the four branches are merged and the plugin is reinstalled. That shows `peers`, the refuter and the slice 5 rules in live use, and whether `route-hint`, if it is still on, ever fires.
