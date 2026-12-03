---
name: debug
description: Systematic debugging (reproduce, isolate the root cause, fix the cause not the symptom, prove it with a regression test). Use whenever behaviour is wrong and the user cannot say why, especially intermittent or timing-dependent bugs ("sometimes", "randomly", "about once a week", "we cannot tell why", "no idea why", "flaky", double-charges, races), and whenever the user says "fix it" about a bug you did not just introduce, even if a cause looks plausible on first read, because a plausible cause is a hypothesis until it is reproduced. Skip only for typos and one-line mistakes you can literally see.
---

# Systematic debugging

A bug you can't reproduce, you can't fix — you can only guess, and a guess edits the symptom while the cause survives. Work the phases in order; do not jump to a fix because one looks plausible. Per the working method, never surface a hypothesis as the diagnosis: a cause is confirmed only when you have seen it produce the failure and seen the fix remove it.

## Phase 1 — Build a failing loop
Build the loop before forming any hypothesis, and before touching any code. The loop is one command that runs in seconds and fails while the bug is present: a unit test, a script that calls the endpoint and checks the answer, a CLI run piped into a check. Capture the exact inputs, environment, and the smallest sequence of steps that still fails; write down observed vs expected precisely. Shrink it until one run takes seconds, because a loop that takes minutes gets run three times and then abandoned for guessing.

Test every hypothesis by running the loop, not by reading code and deciding it must be the cause. For an intermittent bug, the loop runs the repro many times (50 runs, say) and prints a failure count, such as 3 of 50. A fix is proved when the count reaches 0 over at least as many runs. Hunt what differs between a passing and a failing run (timing, order, data, cached state): that variance is the lead. No loop → stop and get one (a failing input, logs, the user's exact steps); do not "fix" blind.

## Phase 2 — Isolate the root cause
Narrow until you can point at the line and say why it's wrong.
- **Bisect the space.** Which layer (UI, state, network, DB), which module, which call — halve the search each step. For a regression, `git bisect` or diff against the last known-good commit.
- **Read real values at the boundary** where correct becomes wrong — instrument with a log/breakpoint rather than assume. Check each assumption against actual output; the bug is usually an assumption you were sure of.
- **Separate trigger from cause.** The trigger is what the user did; the cause is why the code mishandles it. Ask "why" down the chain until the answer is code you can change, not another symptom.
- **The layer-ordering trap.** When a fix to the line that looks responsible has no effect, stop editing it and find the layer that runs before or after it and wins. Middleware order, config precedence, the CSS cascade, a cache in front, and a later hook that overwrites the value are the usual winners. Log at each layer the value passes through to see which one wins, then fix there.
Stop when you can state it in one line: "input X reaches line Y, which does Z, and Z is wrong because W."

## Phase 3 — Fix the cause
Fix W, not the symptom. A real root-cause fix should also kill any sibling symptoms of the same cause — if it only silences this one call site, you found a symptom, keep going. Follow the CLAUDE.md code standards. Resist "while I'm here" scope creep: note unrelated issues, don't fold them into this change.

## Phase 4 — Prove it
Turn the Phase 1 loop into the regression test, following `/tdd`. For an intermittent bug, the regression test pins the deterministic cause found in Phase 2 (a forced ordering, a frozen clock, a fixed seed), and the 50-run stress loop stays a local tool, because a stress loop in the suite is slow and fails 1-in-N. Run it against the **unfixed** code and watch it fail for the right reason, then apply the fix and watch it pass: that ordering is the proof the test actually guards this bug. This is the one sanctioned exception to tests-before-code — the repro test may be written after diagnosis, but it must still be seen to fail before the fix lands. Then run the full suite (a fix that reddens another test isn't done) and `/verify` the affected flow end-to-end. Leave the regression test in — it is the receipt.

## Rationalizations
Each of these has ended a debugging session early with the cause still in the code.

| Excuse | Reality |
|---|---|
| I can see the bug, so I'll just fix it. | A cause you can see is a hypothesis. Without the loop you cannot tell the fix worked, and the regression test has nothing to start from. |
| It won't reproduce, so I'll add a guard or a retry. | A guard hides the symptom and keeps the cause, and the next caller hits it with no error to show where. Get the loop first: logs, the user's exact input, a stress run. |
| It passed once after the fix, so it's fixed. | At a 1-in-20 failure rate, one green run proves nothing. Run the loop as many times as it took to see it fail, and count. |
| The machine is slow; raise the timeout. | A longer timeout hides a race until the machine gets slower. A wrong value means a race in the product; a missing element or timeout usually means saturation. Find which before touching a budget. |
| While I'm here, I'll fix this other thing too. | It widens the diff the regression test has to explain and hides which change fixed the bug. Note it and fix it in its own change. |
| The fix touches one line, so the full suite can wait. | One line can break a caller three modules away. Run the full suite and `/verify` the flow. |

## Report
State the root cause in one sentence (cause, not symptom), the fix, the regression test now guarding it, and anything you deliberately left unfixed. If the bug was an instance of a wider class of mistake, that is a `/retro` lesson — say so.
