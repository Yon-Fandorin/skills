# Tests

Shared rules for writing, running, and maintaining tests in any language. Repository test rules override them. Placement and syntax stay with the code-placement and language references.

## Decide Whether To Add A Test

Before writing a test, complete this sentence: "This test fails when ...". Name a plausible mistake in product code and what it would break. Add the test when the sentence is concrete and no existing test already fails for that mistake. Otherwise add none.

Good reasons to add one:

- The change adds a branch, boundary, state transition, or error path.
- A bug was fixed. The test must fail without the fix.
- A mistake would lose money or data, weaken permissions, identity, privacy, or age limits, or stop a main flow. This holds for one-line code too: dropping a field while converting a stored record is a small mistake with a large effect.

Do not add a test that:

- repeats a constant, default, or configuration value;
- sets a value and reads the same value back, or checks what the language, framework, or a mock guarantees;
- searches source files or prompts for expected text;
- copies product logic into the test and checks the copy;
- calls a function that no product code uses;
- repeats a covered path with another whitespace, casing, or wording variant;
- replays one incident, compares models, or depends on a specific production record;
- cannot fail, such as one that skips when data is missing, swallows errors, or checks only that a page opened.

## Write The Test

- Search for existing tests of the same function first. When the steps and assertions match and only the input differs, add a row to a table test. Keep a separate test when rows would need their own branches or callbacks.
- Put the case name or input in the failure message of a table test.
- Call the function or interface that product code calls, and assert the result a caller can observe: the returned value, stored state, or outgoing request.
- Choose input that exposes the mistake. Give each item a different value when a mix-up matters, and cover both sides of a boundary.
- Name the test after what it asserts. Do not claim a check that the body does not make.
- Keep a fixture inside its only test until a second test needs it.

## Run Related Tests

Run only the related tests, both for a baseline before editing and for verification afterwards. When continuous integration (CI) runs the full suite, leave the full suite to it. Related tests are those that:

- call the changed code directly;
- check a caller or consumer whose result the change can alter;
- check a contract the change touches, such as an API shape, stored format, or query.

Choose them from the changed symbols and their callers, not only from the file name. Confirm that the filter ran at least one test; a filter that matches nothing also reports success.

- Check the CI configuration and test commands before the first run, so that a bare "run all tests" command does not start the full suite by habit.
- Widen the run when the change reaches many callers: shared helpers, common types, schemas, test support, dependencies, or build settings. Run the affected package, or the full suite when the effect has no clear limit.
- Run the full suite once before handoff when neither CI nor another required check runs it.
- For changes limited to model names, prices, copy, or comments, run the formatter and the closest related test, if one exists.
- Do not rerun a passing test until code it depends on changes. Skip a separate compile check when building the tests already covers the same target.
- Report which tests ran, which did not, and which are left to CI. A skipped or ignored test did not pass.

## Keep Related Tests Current

Read the related tests before editing the code, then update them in the same change.

- When a test fails after an intended behavior change, first decide whether the product or the expectation is wrong. Do not change an expected value only to make the test pass.
- When a changed behavior makes no related test fail, the tests miss it or no longer reach it. Apply "Decide Whether To Add A Test".
- Update names, comments, fixtures, and mock responses together with the behavior. A mock that keeps an old response shape hides a broken contract.
- When a feature is removed or replaced, remove its tests, helpers, fixtures, and evaluation scripts too.
- Treat these as signs of a stale test: it is always skipped, no command or CI job runs it, it looks for text or a route that no longer exists, or its name describes something else.

Fix stale tests that cover the code being changed. Report others without widening the change; clean up a whole suite only on request.

## Remove And Merge Tests

- Before removing a test, state the mistake it catches and name the remaining test that fails for it. Read that test's body and confirm it runs in the normal suite. If there is none, keep the check or move it into an existing test. Short code or a simple assertion does not show that a test is redundant.
- A test that matches the "do not add" list has no coverage to preserve. When it was aimed at a real risk, replace it with one that calls the product code.
- When merging tests, keep every distinct input and assertion.

## Record The Result

For each added test, record the mistake it catches; remove the test when there is no answer. For each removed test, record its covering test or the "do not add" item it matches.
