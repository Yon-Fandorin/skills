# Code Wright Lessons

Maintainer notes for revising this skill; task runs do not load this file.
Keep reusable decision criteria here; leave project cases, patches, comparison
outputs, and execution history out of this file.

## Behavior-preserving changes

Name the concrete maintenance cost and the contract a refactor must preserve.
Keep newly discovered bug fixes in a separate scope so passing tests do not
conceal a change to the refactoring objective.

Compare the caller obligations an abstraction removes with the interface and
coupling it adds. Preserve independently changing policies and retain an existing
structure when no observed cost justifies changing it.

A readability pass requires reading the affected flow and identifying concrete
reader difficulty. Formatter output and violation counts do not establish that
declaration order, grouping, expressions, and names are clear.

A rule about where methods may live can move mixed responsibilities without
separating them. Use the operation's callers and dependency direction to decide
which concept owns it.

Structure findings and in-file reading findings are separate review outputs.
A review that reports only structure, or closes the reading side with a general
remark, leaves declaration order, member order, and blank-line rules unchecked
even when the rules are written down. Ask for a verdict per file in each pass.

A delegated review checks what its brief names. Summarizing the rules for the
delegate drops the ones the summary omits; pass the reference paths and the
required verdict shape instead.

An audit without a file list cannot show what it skipped, so "no findings" gets read
as "no problems". List the target first and match the verdicts against it. Tidying
creates placement errors of its own, so judge the touched files again, and give the
loop an end: small remarks never run out.

A shorthand in an implementation brief can invert a rule. "Minimal visibility"
reads as a request for the narrowest modifier, while the rule asks for the
smallest reachable scope. State the decision order, not its slogan. A lint that
covers part of a rule does not show that the rest was followed.

A rule that ranks modifiers last invites workers to remove them by changing an
item's form instead of its owner. State which rewrites do not count as a move,
and pair each with the case where the rewritten call does read better.

Rules that only say when not to split a file leave long files whole, because every
warning favors the current shape. State a positive test beside the warnings, and a
floor that keeps an already tidy tree from being divided further. Check both sides
with raw code from before a known-good reorganization and with the tidy result.

## Test decisions

Placement rules and "update affected tests" do not say which tests are worth
having, so suites fill with checks that cannot catch a product mistake. Ask for the
mistake each test catches before asking where it belongs.

Judging a removal by how trivial the code looks drops checks on short conversions
that carry money, access, or personal data. Require the name of the test that still
fails for the same mistake. State when to add a test beside the list of tests to
avoid, so that the list does not discourage needed coverage.

"Run the nearest tests" can match no test or miss a caller, while running every
suite for each edit spends most of its time compiling unrelated code. Define what
makes a test related, when to widen the run, and who runs the full suite.

## Language and framework boundaries

Keep the implementation and review workflow independent of language and framework.
Load ecosystem references only when the task reaches their decisions. Derive types,
placement, dependency versions, and verification commands from the consuming
repository.

Preserve private test ownership, extractor/body order, nullable-update states,
and server/client boundaries. API renames, custom error macros, fixed HTTP error
statuses, module taxonomies, and syntax migrations need repository authority or
task scope. They are not framework defaults.

Keep version-sensitive mechanics in primary documentation. References should
explain decision boundaries without duplicating API manuals.

## Evaluating instructions

Compare instructions using the same raw artifacts and requests with fresh
execution. Prune additions that have no demonstrated decision value. Record
observed choices, evidence scope, and limitations; a small smoke sample or
equivalent output does not establish general superiority.

## Authoring sources

- [Writing for agents](https://www.aihero.dev/skills-writing-for-agents): branch pointers and observable completion.
- [Codebase design](https://www.aihero.dev/skills-codebase-design): caller cost and the deletion test.
- [Code review](https://www.aihero.dev/skills-code-review): repository standards versus heuristics.
