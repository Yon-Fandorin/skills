---
name: code-wright
description: >-
  Use automatically for requested code or test edits, including one-line bug
  fixes, feature changes, refactoring, and moving modules or tests. Follow
  repository contribution rules and the optional Code Wright profile. Also
  use for reviews specifically focused on code placement or readability of
  an existing change, when the user asks to audit every file of a named package
  or directory, or when asked to configure Code Wright for a repository.
  Not for explanation-only requests, general code or PR reviews,
  architecture-only planning, or whole-codebase quality audits.
---

# Code Wright

Turn approved behavior into the smallest repository-native change, or review that change within the requested scope.

## Sources

Read applicable sources in this order. Earlier sources override later ones; the baseline always supplies unresolved defaults:

1. the user's current request and approved decisions;
2. repository authorities such as scoped `AGENTS.md` and `CONTRIBUTING.md` files;
3. the repository-root `.codewright.toml` profile for language and shape-approval settings;
4. a task-specific reference whose pointer below matches the work;
5. [references/default-contribution-rules.md](references/default-contribution-rules.md) for remaining gaps.

Treat repository authorities and `.codewright.toml` as read-only inputs unless the current task explicitly changes them or the user accepts the first-use setup below. A repository authority always overrides the profile. When repository authorities conflict, follow the nearest applicable authority and report the stale pair.

## First Use And Setup

For implementation, check the active repository root for `.codewright.toml` before exploring code. If it is absent, read [references/repository-language-profile.md](references/repository-language-profile.md) and offer its first-use setup once in the current conversation. Collect unresolved language choices and explain `ask` versus `auto` together. Continue grounding while the answer is pending; do not persist unanswered choices. If the user skips setup or gives no answer, continue the requested work with repository authorities and defaults. If the offer has not reached the user before the handoff, include it once in the handoff. Review-only work stays read-only and does not prompt for setup.

When the user explicitly asks to configure Code Wright, run the same setup whether or not a profile exists. Finish with the resolved settings, files changed, and any settings left at defaults. Do not search other projects for preferences or edit installed skill files to configure a consuming repository.

## Context Pointers

- **Baseline:** Always read [references/default-contribution-rules.md](references/default-contribution-rules.md) before implementation or review.
- **Code placement:** Read [references/code-placement-review.md](references/code-placement-review.md) when assigning new behavior to an owner, moving code or tests, or reviewing file placement, declaration order, or readability.
- **Tests:** Read [references/tests.md](references/tests.md) when a change affects behavior, or when choosing which tests to run, add, update, merge, or remove.
- **Repository profile:** Read [references/repository-language-profile.md](references/repository-language-profile.md) when `.codewright.toml` exists, first-use setup is offered, or the task creates or changes it. Missing approval settings default to `ask`.
- **CLI structure:** Read [references/cli-project-structure.md](references/cli-project-structure.md) when changing CLI topology, command dispatch, CLI test placement, or a CLI application's runtime mode, lifecycle, or platform boundaries.
- **Python code shape:** Read [references/python-code-shape.md](references/python-code-shape.md) for Python contracts, persistence, or readability.
- **TypeScript/React code shape:** Read [references/typescript-react-code-shape.md](references/typescript-react-code-shape.md) when changing client request helpers, API types, component props, or UI orchestration.
- **React readability:** Read [references/react-readability.md](references/react-readability.md) for React/TSX reading flow, types, or imports.
- **Rust:** Read [references/rust-contribution-rules.md](references/rust-contribution-rules.md) when the changed target is Rust.
- **Axum:** Read [references/axum-api-boundaries.md](references/axum-api-boundaries.md) when changing Axum handlers, extractors, middleware, request DTOs, or API schemas.
- **Svelte/SvelteKit:** Read [references/svelte-component-boundaries.md](references/svelte-component-boundaries.md) when changing Svelte components, reactivity, SvelteKit data loading, form actions, or rendering boundaries.
- **Prose editing:** When the authorized change includes a prose-editing pass for comments, API documentation, test descriptions, or maintainer documentation, resolve this `SKILL.md` through installation symlinks and read [shared prose editing](../references/prose-editing.md) in full relative to its real directory for the editing contract if that reference exists. Use the shell to resolve it (for example `realpath` on this file); a file reader that normalizes `..` before following the skill-directory symlink can miss the reference. If it is absent in a standalone installation, use the governing language settings, baseline prose rules, and normal verification and review criteria.

Read the baseline and only the references whose conditions match. Language and framework references can both apply. When no pointer matches, use the repository and baseline without substituting a nearby reference.

The English instructions and examples do not select the language of changed prose or the handoff. Apply the governing language choice separately to each code surface; follow the user's requested language for the handoff.

## Responsibility Boundaries

When an implementation changes an existing root, router, or shared orchestrator, compare the new behavior with that owner's current responsibility. A boundary concern exists when authority assigns the behavior elsewhere, independent concerns would share policy or lifecycle code, or a generic owner would depend on a concrete implementation. Repository authorities decide whether composition-root wiring belongs there.

Start a boundary check when methods are defined outside their type's defining module (for example, a Rust inherent `impl` in another module) or when a type's implementation spans files that handle different concerns. Determine whether the methods are operations of the type's own concept or belong to a separate concept that uses the type. When the scope permits, give the separate concept its own type or module and connect it through the original type's public operations or a narrow interface.

These signals only trigger a check. Size, imports, nesting, and pre-existing debt are also insufficient on their own. Weigh consumer distribution, independent change axes, dependency direction, and required visibility alongside repository authority and the smallest callable surface. Use that evidence to choose a layout that fits the repository.

Treat a module split as a boundary change, not a file move. Identify the dependency direction and smallest callable surface between the new owners. New cross-module visibility is not a violation by count alone, but each exposed item must represent a deliberate boundary operation. If implementation details are widened mainly so sibling modules or tests can reach them, regroup the behavior, nest the consumers or tests under its owner, or expose a cohesive operation instead.

## Run

### Review-only

When the user requests inspection without edits, run **Ground** and **Review** against the requested state. For a working-tree review, include staged, unstaged, and untracked changes; for a branch review, use the requested base or range. Use read-only checks as needed and state which checks ran. Finish with findings or an explicit no-findings verdict, placement rationale, and verification limits. Leave files unchanged; **Confirm shape**, **Implement**, and implementation completion criteria apply only to authorized changes.

### Package audit

Run this only when the user asks to check a whole package or directory, such as before its first release. An ordinary edit or change review keeps its own scope. The audit is read-only, like [Review-only](#review-only), with the package's current files as its target instead of a diff.

1. List the files in scope before reading, for example with `git ls-files <package>`, and state any that you leave out and why.
2. Read every listed file top to bottom and run both passes of **Review** on it. Record a **structure** verdict and an **in-file reading** verdict for each file, including tests, manifests, and package documentation.
3. Compare the list with the verdict table. The audit is incomplete while a file lacks either verdict. "No findings" describes only the files and governing references the audit read.
4. Report required corrections separately from optional tidying and owner decisions, as [Review Result](references/code-placement-review.md#review-result) describes.

After authorized fixes, record both verdicts again for each file they touched, because moving code can leave its tests, documentation, or neighbors out of place. Stop when only preferences that do not impede a reader remain; do not repeat the audit to reach zero remarks.

### Implementation

1. **Ground.** Read the governing sources, current tree, entry point, nearest owners, tests, and diff. For each requested behavior, name the smallest repository-authorized owner. When it touches a root, router, or shared orchestrator, state that owner's existing responsibility and apply the responsibility-boundary check above before editing. If the check finds an authority conflict or a concern that the approved scope and existing shape do not resolve, request an owner decision before editing. Finish with the requested behavior, intended owners, and verification surface stated explicitly; label assumptions.
2. **Confirm shape.** When the change introduces or moves a directory, module, or test hierarchy, show the proposed tree, one responsibility per part, and the intended dependency direction and shared surface between parts. An existing approved hierarchy satisfies this step when the change extends it consistently without widening that surface. Otherwise, `approval.shape = "ask"` (the default) waits for approval: end the turn after presenting the shape and edit nothing until the user approves it. A request to restructure or an unanswered setup offer does not approve a proposed shape. `"auto"` continues after that brief explanation only when the shape stays within the requested task and ownership is settled. Auto approval does not settle new product, security, trust, or ownership decisions, override a user or repository requirement to wait, or grant tool permissions or external-action authority. Resolve those decisions before editing, regardless of this setting.
3. **Implement.** Change one cohesive scope. For a behavior-preserving refactor, name the concrete maintenance cost and preserved contract before editing; keep discovered behavior changes in a separately authorized scope. Update its owned tests and documentation when the change affects them; decide which tests to add or remove with the test reference. When the authorized change includes a prose-editing pass for comments, API documentation, test descriptions, or maintainer documentation, call the Skill tool with "humanizer" on that changed prose in embedded mode under the shared editing contract; when no `humanizer` skill is installed or the host has no Skill tool, read the pinned Humanizer file named in that reference instead. If implementation reveals a boundary concern or conflicts with governing ownership and the approved scope and shape do not resolve it, stop and request an owner decision. Finish when every changed line belongs to that scope and, when a prose-editing pass is authorized, Humanizer (the skill or the pinned file) or the standalone native pass ran on the changed prose.

   Keep existing responsibility boundaries during a behavior-preserving move or extraction. When the task is limited to the move or extraction, list a responsibility-boundary review of the moved structure as pending in the handoff. If the user requests that review for the same scope, apply the [Responsibility Boundaries](#responsibility-boundaries) checks.

4. **Verify.** Run the repository formatter, compiler or linter, and the related tests chosen with the test reference. Finish with each required check passing or its missing result explained. A moved test is verified only by a command that discovers or compiles its new location.
5. **Review.** Read the final diff and tree against every governing source and repeat the boundary check. Run two passes and record a verdict for each changed file in both: **structure** (ownership, placement, visibility, test location) and **in-file reading** (read the file top to bottom: declaration order, member order kept across definitions, constructors, patterns, and match arms, blank lines and logical steps, names and expressions, per the baseline Declaration Order and Readability rules and the language reference). A general remark such as "mostly clear" is not a verdict, and findings in one pass do not stand in for the other. For added or removed tests, also record the reasons the test reference asks for. Use the code-placement reference when its trigger applies. If a structural change affects two or more children of one parent, review their combined final topology; justify sibling-versus-child placement with the evidence above, including authorized entrypoint or public surfaces, and descend support code with one clear owner when the dependency direction permits. Separate scope reviews do not replace this parent-scoped pass, and shorter listings alone do not justify grouping. Resolve known stale paths, ownership, visibility, comments, test placement, or unrelated churn within the authorized scope, or report the finding. Compare claims in the changed scope with actual behavior, boundary conditions, and governing contracts. A review covers only the state it inspected; after review-driven edits, run affected checks and re-review the updated final diff in any user-requested review mode before completion.

### Delegated work

When another agent or model performs any part of **Review**, pass the paths of the governing references instead of a summary of their rules, and require the per-file verdicts for both passes. A delegated review covers only the rules it was given; when its report lacks either pass or a changed file, the review is incomplete.

Pass the same reference paths when delegating **Implement**. If the worker cannot read them, quote the applicable rules in full; a shorthand such as "minimal visibility" can lead to the opposite of the written rule.

## Done When

For setup-only work, the requested settings are saved and validated, unrelated content is preserved, and the handoff names the effective settings and files changed. A skipped optional setup creates no files. Implementation completion requires:

- the requested code, test, or placement change is complete, affected tests are updated, and each added or removed test has its recorded reason;
- every changed responsibility has a clear owner, and every changed file follows the applicable rules;
- every changed file has a recorded structure verdict and in-file reading verdict from **Review**;
- every required check passed, or each missing check has an explicit reason;
- the handoff names the outcome, verification, and unresolved decisions, including any first-use setup offer that has not yet reached the user;
- commit readiness is claimed only when no owner decision remains unresolved and no known rule violation remains.
