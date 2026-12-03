# DevTeam — an agent team for Claude Code

A lean, credit-efficient development pipeline: **4 agents + 10 skills + a house voice + four hooks**, orchestrated by the main Claude Code session.

## Design philosophy

The main session is the orchestrator AND the implementer (backend + frontend). It has the full conversation context; subagents start cold and must re-read everything, which costs credits and loses information. So:

- **Agents** (separate context windows) exist only where isolation is a *feature* — a reviewer that hasn't seen the implementer's reasoning can't be biased by it.
- **Skills** (process checklists loaded into the main session) handle everything that is knowledge rather than a fresh pair of eyes. They cost almost nothing.
- **Built-ins are reused**, not duplicated: `/code-review` (logic-bug review), `/verify` (end-to-end verification), `/security-review`, and plan mode already cover the "code reviewer", "QA", and part of the "architect" roles.

Sources for this shape: Anthropic's [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) (use the simplest structure that works), [multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system) (multi-agent ≈ 15× token cost — only worth it when isolation or parallel reading pays for itself), and [Claude Code best practices](https://www.anthropic.com/engineering/claude-code-best-practices) (TDD workflow with tests committed before implementation).

## The team

| Member | Kind | Model | Job | When it runs |
|---|---|---|---|---|
| main session | — | your choice | Orchestrates, implements front + back, writes tests | always |
| `architect` | agent | inherit | Requirements → stack, structure, data model, contracts, ADR drafts | project kickoff / structural features |
| `test-guardian` | agent | sonnet | Audits tests: fail-first, spec coverage, tautologies (PRE); weakened tests, gamed implementations, added suppressions and skips, deleted tests, a lower test count (POST) | Stage 2 of `/feature`, then Stage 5 only if the tests moved or an added code line carries a suppression or skip marker |
| `refuter` | agent | sonnet | Tries to refute each review finding against the code; returns confirmed, needs-validation (names the missing fact), or rejected, each with evidence | Stage 5 of `/feature`, after `/code-review` or POST returns findings |
| `design-reviewer` | agent | sonnet | Visual consistency, UX heuristics, responsiveness, accessibility — from screenshots at 375/768/1440; reports responsiveness as unverified if it cannot render the app | after UI changes |
| `/project` | skill | — | System-level pipeline: discovery → architecture → walking skeleton → roadmap → build loop; resumes from `docs/roadmap.md` in any new chat | new app/system, or resuming one |
| `/discover` | skill | — | Requirements discovery: interrogate the idea, research the landscape, write `docs/brief.md`, including the Terms later stages name things with | project conception / fuzzy scope |
| `/adopt` | skill | — | Onboard an existing codebase: survey the code, reconstruct brief/ADRs/roadmap with an honest baseline, queue fixes as roadmap slices | existing project without `docs/` state files |
| `/feature` | skill | — | The pipeline: scope → architecture → red → green → verify → review → refute → hygiene → retro check | any non-trivial feature |
| `/tdd` | skill | — | How to write tests that catch bugs, not tests that pass; characterization tests with a sabotage check for legacy code; a rationalization table | whenever writing tests |
| `/debug` | skill | — | Systematic debugging: build a failing loop → isolate the root cause (including the layer-ordering trap) → fix the cause → prove it with a regression test | behavior is wrong and the cause isn't obvious |
| `/retro` | skill | — | Self-improvement loop: turn a lesson that clears the bar into the cheapest durable fix (test, then hook, then skill, then CLAUDE.md) | `/feature` runs the check at the end of every slice; also when a correction keeps recurring |
| `/adr` | skill | — | Record decisions in `docs/adr/` | any stack/structure decision |
| `/hygiene` | skill | — | File placement/size, dead code, gitignore, secrets, doc freshness | before committing |
| `/edge` | skill | — | Award-grade design direction for user-facing UI: five laws, six dials, six named profiles (Swiss, brutalist, dark-luxury, immersive, editorial, hybrid), a free-only stack, and non-negotiable accessibility and performance floors | before designing a site or UI that should feel bold, premium, or experimental |
| `Plain` | output style | — | How answers read: answer first, plain language, no filler — and the evidence (errors, security findings, test failures) never compressed | every response, automatically, whenever the plugin is enabled |
| `money-gate` | hook | — | Mechanical floor under the money rule: any tool call that can bill (push, Actions, deploy, publish, CI config, metered model API) gets a permission prompt naming the charge, even in auto mode | every matching tool call, automatically |
| `peers` | hook | — | Lets two sessions you opened on one project find each other: a one-line notice of each live peer on every prompt, a heartbeat, a permission prompt before editing a peer's worktree, and cleanup when a session closes | every prompt, Bash call and edit, automatically |
| `config-guard` | hook | — | Mechanical floor under "never weaken a check": changing an existing lint, formatter, type-checker, test-runner or git-hook config, or bypassing hooks (`--no-verify`, `core.hooksPath`, `HUSKY=0`), gets a permission prompt | every matching tool call, automatically |
| `route-hint` | hook | — | Routing nudge: when a prompt matches a trigger phrase in `hooks/route-hint.tsv`, adds one line naming the DevTeam skill it reads like and the phrase that matched. Precision first (never a wrong skill on the router, held-out and quiet tables), once per skill per session, silent on `/` commands. No tokens, but not free in time: it starts `awk` on every prompt, measured at 194 ms (quiet) and 295 ms (hinted) per prompt on a Windows machine where a bare `sh` start takes 57 ms; `DEVTEAM_ROUTE_HINT=off` turns it off | every prompt, automatically |
| `graphify` | external tool (optional) | — | Context engine: local knowledge graph of the codebase; structural questions go to the graph instead of file reads | codebases past ~50 source files |

Plus [CLAUDE.template.md](CLAUDE.template.md) — the standards file you install as your `CLAUDE.md`, loaded automatically every session (the money hard-stop, testing rules, code standards, definition of done).

## How answers read: the Plain output style

Style is not a skill. Skills load when they are invoked or when their description matches, but *how you answer* has to apply on every turn — so this ships as an [output style](https://code.claude.com/docs/en/output-styles) instead, in [output-styles/plain.md](output-styles/plain.md).

It sets `keep-coding-instructions: true`, so only the voice changes — scope, tests, verification, and the code standards are untouched. Three rules do most of the work:

- **Answer first.** The result, then the reasoning. A reader who stops after two lines still has what they asked for.
- **Cut any sentence that would fit unchanged in a different conversation.** One test that removes preamble, recap, tool-call narration, and the offer to help further, without maintaining a banned-phrases list.
- **Brevity is a rule about prose, never about evidence.** Error output stays verbatim, security and data-loss findings stay whole, test failures stay named down to the assertion, and bad news is stated up front instead of softened.

Jargon is glossed, not laundered: the real term stays (you need it to search the code) and gets explained once in a clause. And terseness only works when depth is one word away — say **"elaborate"** for the full teaching version, after which the default resumes on its own.

It ships with `force-for-plugin: true`, which means it applies whenever the plugin is enabled and **overrides your `outputStyle` setting**. If you would rather choose your style per project, set that field to `false` in the file and pick `Plain` yourself from `/config`.

Output styles don't reach subagents — they run their own system prompts — so the same floor is restated as a **Voice** section in [CLAUDE.template.md](CLAUDE.template.md) and as one line in each agent's report format.

## Mechanical floor: the money-gate hook

Apart from the hooks, everything in this plugin is a prompt, which holds only as long as the model remembers it. The money rule is the one place where a slip costs real money, so it also gets a mechanical check: [hooks/money-gate.sh](hooks/money-gate.sh), registered as a `PreToolUse` hook in [hooks/hooks.json](hooks/hooks.json).

- **What it watches.** `Bash` and `PowerShell` commands for `git push` (not `--dry-run`), `gh workflow run|enable`, `gh run rerun`, `gh pr create|merge`, commands that *write* a CI workflow file (redirects, `tee`, `cp`/`mv` into the folder, `sed -i`, `curl -o`, `Set-Content`, `git add`, and similar; reading, grepping, or downloading a file whose URL mentions the folder never asks), deploy and provisioning CLIs (`vercel`, `netlify deploy`, `wrangler deploy`, `fly deploy`, `docker push`, `terraform apply`, `pulumi up`, `cdk|sam|serverless|firebase deploy`, `railway up`, `heroku create`, `supabase … deploy|push`, `aws … create|run|start|put|deploy|invoke`, `gcloud … deploy|create|submit`, `az … create`), package publishing (`npm|pnpm|yarn|cargo publish`, `twine upload`, `gem|nuget push`), and network calls (`curl`, `wget`, `Invoke-RestMethod`, …) to metered model APIs (`api.openai.com`, `api.anthropic.com`, …). Commands are checked one segment at a time (split on `;`, `&&`, `|`, newlines), so `--dry-run` only exempts its own segment. Matching ignores case and accepts full paths and `.exe`/`.cmd` suffixes. `Write`/`Edit` calls whose path is a CI/CD config (`.github/workflows/`, `.gitlab-ci.yml`, `.circleci/`, `Jenkinsfile`, `azure-pipelines.yml`, `bitbucket-pipelines.yml`, `.buildkite/`, `.travis.yml`, `cloudbuild.yml`).
- **What it does on a match.** Returns `permissionDecision: "ask"` with a reason you can decide from on its own: the command segment (or file) that matched, what it does, and the cost as one of `bills now`, `can bill now`, `bills later`, `no charge, but public and permanent`, or `free by itself`, with the meter and account. When several segments match, the most expensive is shown. For example: ``Command: `git push origin main`. What it does: pushes commits to a remote. Cost: can bill now - if the target branch has GitHub Actions workflows, the push starts runs billed as Actions minutes…``. Claude Code then shows you a permission prompt labelled `[plugin:devteam]`, even in auto mode. In a headless `claude -p` run there is nobody to ask, so the call is denied and Claude reads the reason — which is the right outcome unattended.
- **What it never does.** It never approves anything and never denies on its own, because the rule asks for *explicit per-instance approval*, and the prompt is exactly that. The CLAUDE.md rule stays the ceiling: Claude is supposed to name the charge *before* the tool call, so reaching this prompt without having asked first is itself a failure. For a hard wall, add a deny rule in your settings, e.g. `"deny": ["Bash(git push*)"]`.
- **False positives** cost one click, but they also teach you to click through, so the hook keeps them rare: `vercel dev`, `wrangler dev`, reads of CI files, and downloads from URLs that mention the CI folder are let through. Known remaining ones: a heredoc whose text mentions a billable command, and `cat vercel`-style arguments named like a CLI. Known misses: writes from inside `python -c`/`node -e`, through shell variables, or to a destination path containing a space.
- **Speed.** It runs on every shell call. Commands with no billable trigger word are dismissed by shell pattern matching alone (about 70–90 ms per call in Git Bash on Windows, against 500–850 ms for the previous version); commands that contain one take about 300 ms.
- **Requirements.** POSIX `sh`, `grep -E`, `sed`, `tr` — present on macOS, Linux, and in Git Bash, which Claude Code on Windows already requires. No jq, no node.
- **Testing it.** `sh tests/money-gate.test.sh` runs 237 cases (every rule must ask with the right segment and cost class; every known false positive must stay silent; four real commands that once raised false prompts are fixtures). It needs `node` or `python` for the JSON validity check and takes about two minutes on Windows. For a single payload: `printf '{"tool_name":"Bash","tool_input":{"command":"git push"}}' | sh hooks/money-gate.sh` prints the `ask` decision; `npm test` prints nothing (no decision = normal permission flow).

## Mechanical floor: the config-guard hook

The cheapest way to make a failing check pass is to change the check: add an ignore to `.eslintrc.json`, drop a rule from `[tool.ruff]`, set `"test": "echo ok"`, or commit with `--no-verify`. CLAUDE.md forbids that; [hooks/config-guard.sh](hooks/config-guard.sh) (with its slow path in three `hooks/config-guard*.awk` files) is the mechanical check under it, registered next to the money gate in [hooks/hooks.json](hooks/hooks.json). Spec: [docs/specs/config-guard.md](docs/specs/config-guard.md).

- **What it watches.**
  - `Write`/`Edit`/`MultiEdit` on an **existing** lint, formatter, type-checker, test-runner or git-hook config, matched by exact basename in any folder (`.eslintrc*`, `eslint.config.*`, `biome.json`, `ruff.toml`, `.prettierrc*`, `.editorconfig`, `mypy.ini`, `jest.config.*`, `vitest.config.*`, `pytest.ini`, `tox.ini`, `.coveragerc`, `.pre-commit-config.yaml`, `.husky/*`, `.git/hooks/*`, and about 60 more; the full table is in the spec). Creating a config that does not exist yet passes silently, so scaffolding a new project is never interrupted.
  - Shared files (`package.json`, `pyproject.toml`, `setup.cfg`, `Cargo.toml`, `tsconfig*.json`) ask only when the edit changes their tool-config part: the `jest`/`eslintConfig`/`prettier`/… blocks and the `test`/`lint`/`format`/`typecheck` scripts, the `[tool.ruff]`/`[tool.pytest…]`/`[flake8]`/`[lints]` sections, the `strict*`/`noImplicit*`/`skipLibCheck` keys. Bumping a dependency stays silent.
  - Shell commands that write, move or delete an existing guarded file (`>`, `tee`, `sed -i`, `cp`/`mv`/`rm`, `Set-Content`, `Remove-Item`, `curl -o`, `chmod` on a hook, and similar), and hook bypasses: `--no-verify` on any `git` command, `git commit -n`, `core.hooksPath` set or unset, `HUSKY=0`, `LEFTHOOK=0`, `SKIP=… git`, and skipped signing.
- **What it does on a match.** Asks, the same way the money gate does: ``File: `.eslintrc.json`. What it does: changes existing lint config. Why it matters: loosening a lint, format, type or test setting can make a failing check pass without fixing the code.`` Approve when you asked for the change. It never approves and never denies.
- **Known misses.** Upper-case config names, shell edits of the shared files, writes from inside `python -c`/`node -e` or through variables, paths with spaces, and Vitest config kept inside `vite.config.*`.
- **Speed.** Calls that name no guarded file and no bypass word are dismissed by shell builtins alone, about 6 ms on top of starting `sh` (60–70 ms per call in total in Git Bash on Windows). A shell command that mentions one goes through one awk process, about 150–170 ms.
- **Testing it.** `python -m unittest discover -s tests` includes 4 config-guard modules (`tests/test_config_guard_*.py`): every basename in the spec's table, every shell form and bypass, the shared-file comparisons, and the hook contract (valid JSON, exit 0, the builtins-only fast path, the executable bit).

## Two sessions on one project

Open two sessions on the same repo and ask each for a roadmap item. They coordinate instead of colliding (spec: [docs/specs/parallel-sessions.md](docs/specs/parallel-sessions.md)):
- **They find each other.** `/feature` Stage 0 registers the session in a small registry inside `.git/devteam/` (shared by every worktree of the clone, never committed), and the `peers` hook prints a `DevTeam peer:` line on every prompt while another session is live.
- **They decide.** Each claims its slice; a claim is a `mkdir`, so two sessions can never hold one slice. Independent slices run in parallel, each in its own worktree on `slice/<slug>`. Same slice, overlapping files or a dependency gets advice against it with the reason, and you can override.
- **They talk.** Sessions message each other with SendMessage at claim, after a merge ("rebase"), and before touching a path the other's spec names. You never relay.
- **They merge one at a time.** Under a merge lock: rebase, full suite, roadmap update, fast-forward main. A red suite never merges.
- **They clean up.** `prune` (run on every claim, lock and merge, and by `/hygiene`) removes dead sessions' records, claims and locks and merged `slice/*` worktrees and branches. It never deletes unmerged commits or uncommitted changes; it lists them as `kept:`. A closing session removes its own record through the `SessionEnd` hook.

The helper is [hooks/devteam-session.sh](hooks/devteam-session.sh) (`status` shows who is working where). The hook is [hooks/peers.sh](hooks/peers.sh), builtins only on its hot paths: 2–7 ms on top of starting `sh` with five sessions registered (measured on Windows).

## Usage

```
/project I want an app that tracks my climbing training and suggests sessions
```
takes an idea from conception to v1 across as many chats as it needs.
```
/feature Users can reset their password via an emailed link
```
runs one slice's pipeline. For questions of structure only: "launch the architect agent to design X". For a cleanup pass: `/hygiene`.
```
/adopt
```
run inside an existing project takes it into the pipeline: it surveys the code, reconstructs `docs/brief.md`, retroactive ADRs, and a roadmap whose Milestone 0 stabilizes whatever blocks TDD (missing tests, broken build, hygiene issues). After adoption the project behaves like any `/project` resume — refactors and new features are just roadmap slices.

## Continuity across chats (why there is no top-level orchestrator agent)

Nothing conversational survives a chat change — not the main session's context and not a subagent's, so an "orchestrator agent" would lose its memory exactly when you need it. Durable state therefore lives in repo files, which every new session reads for free:

- `docs/brief.md` — what we're building and why (from `/discover`)
- `docs/adr/` — every decision and its reasoning (from `/adr`)
- `docs/roadmap.md` — milestones, checked-off slices, and a **Current state** section updated at the end of every session (from `/project`)
- `docs/specs/` — acceptance criteria per feature (from `/feature`)

CLAUDE.md instructs each new session to read **Current state** before doing anything, so "changing chats" costs one file read, not a re-explanation. (`claude --resume` can also reopen a previous conversation, but treat that as a convenience — the files are the source of truth.)

## Roles deliberately NOT built as agents

- **Orchestrator** — the main session with the `/feature` skill *is* the orchestrator. A subagent can't orchestrate: it can't see your conversation or steer the main loop.
- **Backend / frontend engineers** — one implementer with full context beats two specialists split across the API boundary, which is where integration bugs live.
- **QA tester** — covered by test-guardian + `/verify` + `/code-review`.
- **DB/cloud & deployment experts** — architecture-time concerns (the architect covers them) until you have a real deployment target. When you do, add a `deploy` skill encoding *your* pipeline (provider, environments, rollback steps) — a generic deployment agent guessing at your infra would waste credits. Same trigger for a dedicated DB agent: complex migrations on a live database.
- **Designer (generative)** — the design-reviewer *judges*; generating design is best done in the main session (iterating visually with screenshots), optionally seeded with inspiration examples passed to the reviewer as the reference design language.

## Context engine (optional): Graphify

[Graphify](https://github.com/Graphify-Labs/graphify) (MIT, open source, runs locally) turns the codebase into a queryable knowledge graph — `graphify query "what connects X to Y"` instead of grep-and-read. It attacks the two biggest context costs this team has: cold-start agents re-reading the repo, and exploratory file reads in the main session.

- **Free for code**: extraction is deterministic tree-sitter parsing — no LLM, no tokens, nothing leaves the machine. (API keys are only needed for its optional PDF/image/video extraction, which this team doesn't use.)
- **Install**: `pipx install graphifyy` (double *y* — the single-y PyPI package is unaffiliated), then `graphify install`. Keep the graph fresh with `graphify hook install` (post-commit rebuild).
- **When**: worth it from roughly 50+ source files; on a tiny repo the graph saves nothing. `/project`'s build loop, `/adopt`'s survey, and `/feature`'s Stage 0.5 preflight each switch it on when a codebase crosses the threshold — installing it first (with an announcement) if it's missing. All three check, so the graph gets built on whichever path you arrive by.
- **How the team uses it**: CLAUDE.md routes structural questions to the graph first; the architect agent orients from graph queries instead of re-reading the codebase; `/adopt` surveys from the graph report; `/feature` builds the graph in Stage 0.5 if the repo has outgrown greps, then points the architect's brief at it.

If Graphify isn't installed, everything degrades gracefully to the grep-first rules — no stage depends on it.

## Credit-efficiency rules of thumb

- **Nothing in this pipeline spends real money.** CLAUDE.md's money rule is a hard stop: no CI config, no pipeline run, no deploy, no metered API call without explicit per-instance approval that names the charge. `/project` ships a skeleton with no CI, `/feature` never goes past local commits (never a push), `/hygiene` audits billable automation without running it, `/adopt` inventories it read-only, and the architect must quote the cost surface of every choice. Local commands are free; Actions minutes are not. The `money-gate` hook (section above) is the mechanical floor under this: a push, deploy, publish, CI-config write, or metered-API call gets a permission prompt that names the charge, even when the model forgot to ask.
- Skip pipeline stages that don't apply; `/feature` says to announce skips.
- Small fixes bypass the pipeline entirely (CLAUDE.md says so).
- Reviewer agents run on Sonnet; only the architect inherits your (likely bigger) main model, and it runs rarely.
- Review depth scales to blast radius, not to how hard the slice felt: `/code-review` always runs, test-guardian POST only if the test files changed after PRE or an added code line carries a suppression or skip marker, design-reviewer only if something user-facing did. Whatever does run, launch in parallel — one round-trip instead of three. Their code findings are refuted before they are acted on: one refuter agent per slice checks each against the code, so a wrong finding is recorded as a refusal instead of becoming code.
- Grunt work gets offloaded to cheap models: CLAUDE.md instructs the main session to spawn Haiku/Sonnet subagents for token-heavy mechanical work (scaffolding, bulk edits, running test suites) instead of burning top-model tokens on it. Judgment work never gets delegated — a cold subagent can't be trusted with decisions.
- On larger codebases, the Graphify graph (section above) replaces exploratory reads — one query instead of N file reads, and cold-start agents orient in one round-trip.
- Parallelism stays opt-in: CLAUDE.md only permits fanning out to subagents/worktrees for work that's independent, large, and mechanical-or-read-heavy — a normal slice stays in the main session, where context is free.

### Session habits (the biggest levers — these are yours, not the model's)
1. **One chat per feature slice, not marathon sessions.** Every message re-sends the whole conversation; a 200-message chat makes each new turn expensive. The roadmap's Current state section exists precisely so fresh chats are cheap — use them.
2. **Work in bursts.** The prompt cache lives an hour on a subscription and drops to five minutes once you are drawing on usage credits; replies inside that window re-read history at ~10% of the input price, while the first reply after a longer idle gap re-processes the entire history at full price. `/usage` shows the session's cache hit rate and misses. Batch your thoughts into fewer, fuller messages rather than a drip of one-liners.
3. **Match the model to the session.** Routine implementation sessions run fine on Sonnet (near-Opus at coding, much cheaper); save the top model for architecture, gnarly debugging, and design sessions. If you adopt this, pin the architect agent to `model: opus` so design quality never depends on the session model.
4. **Point at files, don't paste them.** Pasting a big file or log into chat puts it in the permanent (re-billed every turn) history; naming the path lets Claude read just the relevant part once.
5. **Keep the tool surface lean.** Every MCP server's tool definitions load into every session's context whether used or not — only keep servers you actually use. Same for CLAUDE.md: it's loaded every session, so it must stay tight.
6. **Right-size the reviews.** `/code-review` at medium effort for routine slices; the ultra (cloud, multi-agent) tier only for release-critical branches. Run `/fewer-permission-prompts` once to cut approval round-trips.

## Installation

This repo is a Claude Code **plugin** and its own **marketplace**. To install it, run inside Claude Code:

```
/plugin marketplace add sergpapa/DevTeam
/plugin install devteam@devteam
```

That makes the team available in **all** your projects. Skills installed via plugin are namespaced: `/devteam:project`, `/devteam:feature`, `/devteam:adr`, etc. (`/help` lists them). The agents keep their names.

When the repo gets updated, pull the new version with `/plugin marketplace update devteam`.

**The standards file is a separate step.** Plugins can't ship a `CLAUDE.md`, so copy this repo's [CLAUDE.template.md](CLAUDE.template.md) into `~/.claude/CLAUDE.md` (global — applies to every project) or merge it into a project's own `CLAUDE.md`. (It ships as `CLAUDE.template.md` rather than `CLAUDE.md` so sessions working inside this repo don't load the standards twice alongside your installed copy.) If you use the plugin install, the skill names it references are the namespaced ones (`/devteam:feature` instead of `/feature`).

### Alternative: standalone global install (no namespacing, this machine only)

Copy `agents/*` to `~/.claude/agents/`, `skills/*` to `~/.claude/skills/`, and `output-styles/*` to `~/.claude/output-styles/`, and merge `CLAUDE.template.md` into `~/.claude/CLAUDE.md`. Skills keep their short names (`/feature`) and `Plain` becomes a style you pick yourself from `/config` (`force-for-plugin` only applies to plugin-shipped styles), but you won't get marketplace updates — re-copy after changes. Note that same-named files in `~/.claude/` override the plugin versions, so pick one method, not both.

### Local development

Test changes to the team without reinstalling:

```
claude --plugin-dir ./DevTeam
```

then `/reload-plugins` after edits.

Before every release, run the free self-tests next to `claude plugin validate .`:

```
python -m unittest discover -s tests -v
```

They catch what `validate` lets through. A skill whose frontmatter Claude Code cannot parse, such as an unquoted `: ` in a description, loads with no name and disappears from the skill list without an error. A `name` that does not match its folder also passes `validate`. The suite also checks that each skill description says when to use it, that each skill stays under 20 KB, and that no file holds a double-encoded character (an em dash saved as three characters of mojibake).

The suite also includes a free router. It ranks the skill descriptions against [tests/router/cases.tsv](tests/router/cases.tsv), a table of prompts written the way people ask, and fails if a prompt's expected skill does not rank first. It matches words (BM25), not meaning, so it catches a description that has lost its words or that collides with another skill's. Whether a prompt should fire no skill at all needs a model, so that question belongs to the paid evals. Needs Python 3.8+ and git, nothing else. The whole suite takes about 2.5 minutes on Windows, most of it in the parallel-sessions tests, which build real git repositories and worktrees.

### Usage: what each piece costs in real use (free)

`scripts/usage.py` reads your local transcripts (`~/.claude/projects`) and reports, per DevTeam skill, agent and hook, how often it fired over the last 30 days and what it cost in tokens, list-price dollars and time. It makes no model call and no network call. Dollars come from prices it solves out of Claude Code's own `cost-state` records, not from a typed price table.

```
python scripts/usage.py count --replay-route-hint --time-hooks --label pc1 --out docs/usage
python scripts/usage.py report docs/usage/*.json
python scripts/usage.py runs devteam:debug
```

`count` writes an aggregate snapshot per machine. It holds no prompt text, path, project, session or hostname, so it is safe to commit. `--replay-route-hint` sends every real prompt from the window through `hooks/route-hint.sh` in a sandbox, and `--time-hooks` times every registered hook on this machine. `report` merges the machines' snapshots. `runs` lists the sessions that ran one skill, for reading by hand, and prints transcript paths, so it never writes a file. The findings live in [docs/ledger.md](docs/ledger.md). A count over 30 days of transcripts takes about 3 minutes on Windows.

### Evals: does the team actually do what it says?

[evals/](evals/) holds at least one eval case per skill, runnable with [`claude plugin eval`](https://code.claude.com/docs/en/plugin-evals). Each case is a prompt phrased the way a user would type it (never naming the skill) plus graders: a free `tool_used` check that the right skill fired, and a `regex` or `llm` check on the reply — for example that `/feature` stops at acceptance criteria and one batch of questions instead of writing code, that `/debug` reproduces before it patches, that `/hygiene` finds the committed `.env`.

```
claude plugin eval . --runs 1 --ablation none          # cheapest: one run per case, no baseline arm
claude plugin eval . --scaffold                         # full: 3 runs per case, with/without-plugin Δ; needed for the hygiene and adopt cases, whose scaffold.sh builds a fixture repo
claude plugin eval . --case feature-interrogates-first  # one case
```

Every run is a real model call on your account: it counts against your plan's usage (or your API bill), and `llm` graders add three short judge calls per run. The full default run is roughly 9 cases × 3 runs × 2 arms. Start with `--runs 1 --ablation none` and read the `COST` column before scaling up. Runs get read-only tools only (`Read`, `Glob`, `Grep`, `Skill`), so cases grade the reply, not written files — and that is deliberate: native Windows has no sandbox backend, so granting `Bash`/`Write` would refuse every run there. Results land in `evals/results/` (gitignored).
