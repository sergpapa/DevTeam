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
   `claim` fails with exit 1 and names the owner when a live session already holds the slice.
4. `/feature` Stage 0 gains a **Peers** step that runs before the acceptance criteria. It runs `status`. With no live peers it registers, claims the slice, and continues as today, adding nothing to the output beyond one line.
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
    It never force-deletes. An unmerged branch, or a worktree with uncommitted changes, is kept and listed in the output as `kept: <path> (<reason>)`.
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
