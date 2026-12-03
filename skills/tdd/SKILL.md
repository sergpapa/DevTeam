---
name: tdd
description: Rules for writing tests before implementation — how to write tests that catch real bugs instead of tests that merely pass. Use whenever writing, adding or modifying tests (unit tests, failing tests first, then the implementation), standalone or as Stage 2 of /feature.
---

# TDD rules

The point of writing tests first is that the tests encode the SPEC, uncontaminated by knowledge of the implementation. A test you couldn't fail is not a test.

## The red rule
Before writing any implementation, run the new tests and watch them fail — on an assertion or a missing symbol, not on a setup error. A test that passes before the implementation exists is broken; fix it before proceeding. Once tests are approved (test-guardian PRE pass), commit them; they are now the contract.

Two shapes pass vacuously and are the usual offenders:
- **Negative assertions** ("X did not happen", "no query fired") hold trivially while the code path doesn't exist yet. Lift the guard mid-test and prove the thing *does* happen, so the assertion has teeth.
- **Shape checks** (`typeof x === 'function'`, "the prop exists") are satisfied by any implementation, including a wrong one. Assert that the effect lands where the app actually reads it.

## The self-check before PRE
Run these three checks yourself before you launch test-guardian PRE. Its first verdict has been FAIL in every DevTeam slice so far, for these same three reasons, and each FAIL costs a fix round plus a second look.
- **Pair every silent case.** For each test asserting that nothing happens (no output, no prompt, no write), write a paired test on the same setup that asserts the thing does happen. Otherwise an implementation that does nothing passes it.
- **Race anything atomic.** For each lock, claim, or create-if-absent, add a test that starts several processes at once, all racing for it, and asserts exactly one wins. A check-then-act implementation passes every sequential test.
- **Feed it hostile input.** For each input the code parses, cover empty input, garbage that isn't the expected format, a quote or backslash, a space in a path or name, and `..` in anything that becomes a path.

## The immutability rule
During implementation, tests are read-only. If a test seems wrong, stop and surface it to the user with your reasoning — never adjust, loosen, skip, or delete it to get to green. (Refactoring tests is allowed later, as its own reviewed step, never mixed into an implementation change.)

## Legacy code: characterize first
Before changing code that has no tests, write characterization tests that pin what it does today. Drive them at the outermost seam that is cheap to drive (the CLI, the HTTP route, or the public function a caller uses), so they survive the refactor they exist to protect. Behavior that looks wrong is pinned as it is and recorded in the spec or roadmap as a finding, not fixed, because the point is to know what happens now before anything moves.

Characterization tests pass on their first run, so the red rule's proof is the sabotage check instead. For each test or small group, break the pinned behavior in the code on purpose, run the test, watch it fail, then revert the sabotage. A characterization test that stays green under sabotage pins nothing and gets rewritten. Changing a pinned behavior later is its own step, with the user's approval, because it edits a test (the immutability rule).

## Writing tests that catch bugs
- **Test behavior, not implementation**: assert on inputs → observable outputs/effects. Don't assert private state, call order, or call counts when a behavioral assertion exists — those tests break on refactors and pass on bugs.
- **Derive cases from the spec, then add hostile ones**: for each acceptance criterion, the happy path, boundaries (empty, zero, one, max, unicode, very long), invalid input, and error paths for anything that does I/O.
- **One behavior per test**, named for the behavior: `rejects_expired_tokens`, not `test_auth_2`.
- **Arrange–Act–Assert**, with real objects wherever practical. Mock only true externals (network, clock, payment providers, third-party APIs) — never the unit under test, and avoid mocking your own modules; use in-memory fakes or the real thing.
- **The tautology check**: for each test ask "what incorrect implementation would this catch?" If the answer is none — it asserts a mock's own script, compares a value to itself, or pins a magic constant that the implementation will copy — rewrite it.
- **Prefer few strong assertions** on outcomes over many shallow ones on structure.

## Where TDD applies — and where it doesn't
TDD fits logic, APIs, data transformations, and state machines. It fits exploratory UI badly: pixel-level look-and-feel is better iterated visually and judged by the design-reviewer agent. For UI features, TDD the behavior (rendering logic, state, form validation, routing) and leave aesthetics to visual review — do not write brittle snapshot tests as a substitute for design judgment.

**Responsiveness is not all aesthetics — assert the falsifiable part.** "Does this look balanced at 768px" is design judgment, but three things are hard assertions, and a UI slice should carry them in the suite:
- **No horizontal overflow** at 375px (and 320px): `scrollWidth <= clientWidth` on the document and on any scroll container that isn't deliberately horizontal.
- **The breakpoint actually switches** — whatever collapses, stacks, or hides below 768px is asserted present in one layout and absent in the other, at 767/768.
- **Touch targets ≥ 44px** on interactive elements at mobile width.

These belong in tests rather than in review because they are the parts that silently regress: the design-reviewer only runs on slices that touch UI, so without an assertion a later back-end slice can break the mobile layout with nothing watching. They need a real layout engine — Playwright or equivalent against the running app, using the screenshot/browser harness from `/project` Stage 2 — since JSDOM reports zero for every dimension and will pass all three vacuously (see the red rule).

## Rationalizations
Each of these has shipped a suite that passed and caught nothing.

| Excuse | Reality |
|---|---|
| It's too simple to test. | Simple code is where a wrong comparison or an off-by-one hides, and the test costs a minute. If it really is trivial, the test is trivial too. |
| I'll write the tests after the code. | Tests written after the code check what the code does, not what the spec says. They pass on the first run and catch nothing. |
| This test looks wrong, so I'll adjust it to match. | Adjusting a test to fit the code turns the spec into a copy of the bug. Stop and show the user why it looks wrong; the immutability rule applies. |
| It already passes, so it's fine. | A test that passes before the implementation exists cannot fail. Find out why before trusting it; see the red rule. |
| I'll mock our own module to make the test fast. | A mocked module asserts the mock's own script. Use an in-memory fake or the real thing, and mock only the network, the clock, and third parties. |
| The suite is green, so the feature works. | Green says the tests pass, not that they cover the criteria. Map each criterion to a test before calling it done. |
