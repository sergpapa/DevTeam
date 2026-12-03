# Parallel sessions: two sessions on one project coordinate instead of colliding

## Why
The user opens two sessions on one project and asks each for a roadmap item. Today both act as the only orchestrator: they take the same slice or edit the same checkout, and the best case is one of them noticing files change and asking the user to stop the other. Nothing in DevTeam lets a session find out that a peer exists, what it is doing, or where. Source: user report, 2026-12-03.

What already exists: `ListAgents` names the local peer sessions (not their folder or task), `SendMessage` reaches them by name, and plugin hooks run deterministic scripts with no model call.

## Decisions (user, 2026-12-03)
- **Adaptive split.** The user starts the sessions and asks each for a roadmap item. The sessions coordinate and either work in parallel or advise against it, with the reason. The user can override.
- **One worktree per session.** Once a peer is active, each session builds its slice in its own git worktree on its own branch.
- **Each session merges its own slice, under a lock.** No lead session.
- **Cleanup is part of the design.** Registry entries, claims, locks, worktrees and branches left by finished or dead sessions get removed by a script. Nobody has to remember to do it.
- **Roadmap position:** M1 slice 14, built before slice 5. Numbers stay stable because existing specs cite slice numbers.

## Terms
- **Registry**: the folder `<git common dir>/devteam/`. Every worktree of one clone shares the git common dir, and git never commits it.
- **Session record**: `registry/sessions/<session_id>.json`, written by one session. It holds the session id, the `ListAgents` name, the worktree path, the branch, the slice slug, the stage, and a heartbeat time.
- **Live**: a record whose heartbeat is under 30 minutes old. A record that is older is ignored by the hooks and can be pruned.
- **Claim**: the directory `registry/claims/<slice-slug>/`, created with `mkdir`, which either succeeds or fails, so two sessions cannot both claim one slice. Its `owner` file holds the session id.
- **Merge lock**: the directory `registry/merge.lock/`, created the same way, with an `owner` file and a creation time.

## Interface (pinned in Stage 2, 2026-12-03)
- **Files.** `hooks/devteam-session.sh` (the helper CLI), `hooks/peers.sh` (every hook event), `hooks/peers-lib.sh` (shared code, sourced by both), `skills/feature/parallel.md` (the protocol). `/feature` reads `parallel.md` only when a peer exists, so a solo run carries none of it. The skill addresses the CLI as `${CLAUDE_SKILL_DIR}/../../hooks/devteam-session.sh`.
- **Identity.** The CLI takes the session id from `DEVTEAM_SESSION_ID`, else `CLAUDE_CODE_SESSION_ID` (verified: it equals the hook payload's `session_id` and the transcript name). With neither, it exits 2. Hooks read `session_id` and `cwd` from the payload.
- **Time.** `DEVTEAM_NOW` (epoch seconds) overrides the clock, for tests. Live = heartbeat age under 1,800 s. Records expire after 86,400 s. Locks expire after 7,200 s.
- **Record.** One line of JSON with these keys, in this order: `session_id`, `name`, `worktree`, `branch`, `slice`, `stage`, `heartbeat`. `worktree` is the absolute top-level path with `/` separators.
- **Bad input.**
  - An unknown subcommand, a missing `register` flag, or a slice slug that is not `[A-Za-z0-9._-]+` (or is `.` / `..`) exits 2 and writes nothing.
  - `"`, `\` and control characters are removed from `--name`, `--slice` and `--stage` before they are stored, so a record is always one valid JSON line.
  - The hook exits 0 with no output on any payload it cannot read.
- **Main branch.** `main` if it exists, else `master`.
- **Heartbeat.** The `UserPromptSubmit` and `SessionStart` hooks refresh it. So does a `PreToolUse` hook on Bash, PowerShell, Write, Edit and MultiEdit, because a long turn sends no prompts and would otherwise look dead after 30 minutes. A hook rewrites a heartbeat only when it is over 60 s old.
- **Ownership of a path.** A file belongs to the longest worktree path that contains it, out of all live records' worktrees and the top level of the payload's `cwd`. The longest match decides, because the desktop app nests worktrees inside the repo (`.claude/worktrees/<name>`). A nested worktree's file must not count as the outer checkout's.
- **Merging.** It fast-forwards the main checkout (the first entry of `git worktree list`) with `git -C <main checkout> merge --ff-only slice/<slug>`. The roadmap update is committed on the slice branch after the rebase and under the lock, so the merge carries it. Slice branches never touch the roadmap before that.
- **Late peer.** A session that is building in the main checkout when a peer appears moves to a worktree before its next edit. It carries its work over on a `slice/<slug>` branch.

## Acceptance criteria

### A. Presence (hook, no model call)
1. A `SessionStart` and `UserPromptSubmit` hook refreshes this session's heartbeat when it has a record. It prints one line per live peer in the same clone: name, slice, stage, and worktree. It prints nothing when there are no live peers, when the folder is not a git repository, or when the registry does not exist.
2. The hook adds at most 50 ms on top of `sh` start-up when there are 0 to 5 records.

### B. Claim and decide (helper script plus `/feature` Stage 0)
3. A helper script, `devteam-session.sh`, has these subcommands. Each has an exit code and output that tests can check.
   - `register --name N --slice S --stage T`
   - `heartbeat`
   - `claim S`
   - `release S`
   - `status`
   - `lock` / `unlock`
   - `prune [--dead NAME...]`
   `claim` fails with exit 1 and names the owner when a live session already holds the slice. `claim` and `lock` also exit 1, telling the session to `register` first, when the session has no record. `release` and `unlock` exit 1 when the slice or the lock belongs to another session.
   `status` prints one line per live peer (`peer <name> slice=<s> stage=<t> branch=<b> worktree=<w>`), then one line per claim (`claim <slug> <name>`), a `lock <name>` line when the lock is held, and `main <path>` last. With no live peers, its first line is `no peers`.
4. `/feature` Stage 0 gains a **Peers** step that runs before the acceptance criteria. It runs `register`, then `status`. Registering first means that of two sessions starting together, at least the later one sees the other. With no live peers it claims the slice and continues as today, adding nothing to the output beyond one line.
5. With a live peer, the session reads the peer's slice spec and decides:
   - **Parallel** when the slices are independent: no shared files predicted, and neither needs the other's output. It claims, moves into its own worktree on `slice/<slug>`, and messages the peer.
   - **Advise against** when the user asked for the slice the peer holds, when files are predicted to overlap, or when one slice depends on the other. The session names the reason and the specific files or dependency. It offers the safe alternative: a different independent slice, or side work for the peer's slice (Stage 5 reviews, the next slice's Stage 0 spec). It waits for the user.
   - **Override**: the user says go anyway. The session works in its own worktree. Conflicts surface at merge time and are resolved there, never by editing the peer's worktree.
6. The session learns its own name from `ListAgents` ("This session is NAME") and stores it in its record, so peers can `SendMessage` it.

### C. Guard (hook, ask, never block)
7. A `PreToolUse` hook on Write, Edit and MultiEdit asks when the target file lies inside a worktree that a live peer's record names. The prompt names the peer and its slice. Paths outside any peer's worktree pass silently. Like config-guard, it never denies.
8. Two live sessions registered in the same worktree both get the prompt. This is the "same checkout" case, and the prompt tells the session to move to a worktree.

### D. Messaging (skill text)
9. A session sends `SendMessage` to each live peer:
   - when it claims a slice: slice and expected files;
   - after it merges: "main moved, rebase `slice/<x>`";
   - before it edits a path a peer's spec names.
   The user is not asked to relay any of these.

### E. Merge (`/feature` Stage 6 when a peer was active)
10. The session takes the merge lock, rebases its branch on `main`, and runs the full suite. It fast-forwards `main`, rewrites the roadmap's single `Current state`, commits, and releases the lock. It then messages its peers. If the suite fails after the rebase, the session releases the lock and stops with the failure output. It never merges red.
11. While one session holds the lock, a second `lock` fails with exit 1 and names the holder. It succeeds once the holder's record is not live, or the lock is over 2 hours old.

### F. Cleanup (the user's requirement: no leftovers)
12. `prune` removes all of the following:
    - session records over 24 hours old, and records named in `--dead` (names the skill found missing from `ListAgents`);
    - claims whose owner record is gone;
    - a merge lock whose owner record is gone or which is over 2 hours old;
    - `slice/*` worktrees and branches that are fully merged into `main` and have no live owner (`git worktree remove`, `git branch -d`).
    It never deletes unmerged commits or uncommitted changes. An unmerged branch, or a worktree with uncommitted changes, is kept and listed in the output as `kept: <path> (<reason>)`.
    - `<path>` is the worktree path, or the branch name when the branch has no worktree.
    - `<reason>` is `unmerged`, `uncommitted changes`, or `no commits yet`.
    - `no commits yet` covers a worktree on a branch that never had a commit of its own (its reflog has one entry). Such a branch is an ancestor of main the moment it is created, so ancestry alone would delete a peer's new worktree before it registers. Found in Stage 3, 2026-12-03.
    - "Merged" means the branch is an ancestor of the main branch. The branch is then deleted even when the caller's own HEAD is elsewhere, which `git branch -d` would refuse.
12a. Added after /code-review, 2026-12-03:
    - A `SessionEnd` hook removes the closing session's record, its claims and its merge lock, so the next session sees no ghost peer.
    - `prune` protects every `slice/*` branch named by a record still on disk (live or idle), and `slice/<slug>` for every claim, so an open session's worktree is never removed under it.
    - A claim or lock directory with no owner is removed once it is over 2 minutes old by the real clock. That is a session that died between `mkdir` and writing its owner file.
    - A record that exists but cannot be read (mid-rewrite) counts as held.
    - Hooks rewrite heartbeats through a temp file and `mv`.
13. `prune` runs automatically on `register`, `claim` and `lock`, and after every merge. It is silent when there is nothing to remove.
14. `/hygiene` gains a check that runs `prune` and reports anything kept. When the registry is empty, no worktrees are listed beyond the main one, and no `slice/*` branches exist, it reports one line.

### G. Rules text
15. The CLAUDE.template.md parallelism section says the ~15x rule covers subagents and worktrees *we* spawn. Sessions the user opened are already paid for, and they coordinate through this protocol instead of stopping.

## Scope fence (not in this slice)
- Peers on other machines or in cloud sessions: `ListAgents` cannot place them in a folder, and the registry is per-clone.
- Two sessions writing the *same* slice together. This is advised against, and on override each works in its own worktree.
- Waking an idle peer: `SendMessage` delivers, and the peer reads the message on its next turn.

## Assumptions to verify in Stage 2
- Hook payloads carry `session_id` and `cwd` for `SessionStart`, `UserPromptSubmit` and `PreToolUse`.
- A skill can address the helper script by a path that resolves in an installed plugin (`${CLAUDE_PLUGIN_ROOT}`, or the skill's own directory). If neither resolves, the script moves under `hooks/` and the skill tells the session to locate it from the hook's printed line.
- `git rev-parse --git-common-dir` gives the same folder from every worktree on Windows Git Bash.

## Slice record (2026-12-03)
- **Stage 2.** test-guardian PRE: FAIL.
  - 1 critical finding: the `kept:` regex expected a branch name where the spec prints the worktree path.
  - 16 gaps, among them no race test for claim and lock, heartbeat events untested, relative guard paths only tested on the silent side, hostile inputs missing, and loose contract regexes.
  - All were fixed. The suite grew from 75 to 85 tests, all red for the right reason, and test-guardian was not re-run.
- **Stage 3.** Two defects were found by the tests:
  - `prune` and the liveness check overwrote the variables holding the session's own record, so a `claim` could rewrite the record under another session's name.
  - A fresh `slice/*` branch counts as merged by ancestry, so `prune` deleted a peer's new worktree. This added the `no commits yet` reason.
- **Stage 4.** An end-to-end shell run on a scratch repo covered 2 sessions: register, refused claim, guard ask, worktrees, presence line, two merges under the lock, and prune 25 h later. All steps behaved as specified.
- **Stage 5.** No test file changed after the red commit, so test-guardian POST was skipped. There is no UI, so no design review. /code-review (medium) found 10 items, recorded under criterion 12a and in the merge step. 9 were fixed with 11 regression tests in `tests/test_peers_review.py`; 8 were red before the fix.
  - Important: an idle session's worktree was pruned under it.
  - Important: the ff-merge could land on whatever branch the main checkout had.
  - Important: an in-place heartbeat rewrite opened a window for claim theft.
  - Important: a branch rename defeated the `no commits yet` check.
  - Important: there was no SessionEnd cleanup, so ghost peers lingered for 30 minutes.
  - Important: a crashed `mkdir` left an ownerless claim forever.
  - Nit: an unescaped sed lookup.
  - Nit: a dead variable.
  - Nit: a stale README.
- **Rejected (1).** "O(n²) stdin read on large Write payloads." Claude Code sends the hook payload as one JSON line, with newlines in content escaped, so the read loop runs once.
- **Known limits.**
  - A takeover of a dead holder's claim by two sessions at the same moment is best-effort: rename, check, restore.
  - Peers on other machines or in cloud sessions are not seen.
  - Without ListAgents a session cannot be messaged.
  - The ownerless-claim cleanup uses the real clock, not `DEVTEAM_NOW`.

