---
name: pr-writer
description: >-
  Draft, revise, or assess pull request titles and descriptions against the
  changes and validation evidence. Assess the writing separately from code
  review. Publish only when requested.
---

# PR Writer

Match the output to the request. For questions about whether an existing
title or body needs work, follow the assessment path in step 2 and stop.
For writing or editing, return only the requested artifact. Create or update
a hosted PR only when requested.

## 1. Establish the facts

Inspect the request, repository instructions, relevant diff and commits, PR
template, and available validation artifacts. For an existing PR, read its
current text. Check factual claims against the full base-to-head comparison.
If only wording can be assessed from the supplied material, state that scope
and avoid implying that the implementation or tests were verified.

Resolve the comparison base from the user first, then verified task or repository
context. For a draft, identify the relevant diff; for publishing, also verify the
intended base branch and included changes. A default branch alone does not
establish the intended base. Surface ambiguity when it changes the PR's scope.

For consequential claims, keep a private ledger:
`claim | source | status | revision/environment scope`. Distinguish observations,
user-provided facts, and planned work. Reuse earlier checks only while their
relevant behavior remains unchanged; otherwise obtain new evidence or state the
remaining verification need. Keep investigation records out of the PR body.

**Complete when:** the changed behavior and cause are supported, the comparison
scope is known, consequential claims have traceable evidence, and required
template fields and language are recorded. Mark unavailable required values
unresolved instead of guessing.

## 2. Identify what the reviewer needs

Before writing, decide what a reader must understand to judge the change.
Use the same questions for the first draft, the final check, and later
assessments. Keep the answers private unless the user asks for an assessment.

- Who is affected and what changes for them? Does the opening make that
  outcome clear before explaining secondary details?
- Can the reader follow the important order, exceptions, and outcomes in
  the chosen format? Use a sentence or short sequence for simple precedence,
  a table for repeated comparisons, or a diagram when it clarifies branches,
  interactions, or timing. Honor explicit format requirements.
- Which choice, boundary, or trade-off could change a merge decision? Explain
  its practical consequence. A list of implementation details alone can hide it.
- What observation supports the claim? Can a reader tell what happened in the
  important case and where the evidence stops?

### Assess the text

Read the whole description before flagging a gap. A summary can leave a
detail to the section or diagram that explains it. For each potential edit,
ask what a reviewer would misunderstand or decide differently if it stayed
as written. Drop suggestions that only repeat information or exchange equally
clear wording.

For an assessment-only request, report the verdict without rewriting or
publishing the PR. If the text works, say so briefly and stop. Otherwise
point to the passage, explain the consequence, and suggest the smallest
correction. Separate factual errors and missing constraints from optional
clarity improvements. Qualify evidence gaps.

### Draft or revise

Before drafting, use the shell to resolve this `SKILL.md` through installation
symlinks (for example `realpath`); a file reader that normalizes `..` before
following the skill-directory symlink can miss the shared files. Relative to
its real directory, read [shared prose editing](../references/prose-editing.md)
in full for the editing contract. If the shared reference is unavailable in a
standalone installation, use step 3's native pass without fetching a
dependency.

Then read only the closest type's reviewer questions:
[bugfix](templates/bugfix.md), [feature](templates/feature.md),
[refactor](templates/refactor.md), [performance](templates/performance.md),
[infra](templates/infra.md), or [hotfix](templates/hotfix.md).
Use [default](templates/default.md) when no type fits. Map the material questions
into the repository template once; its headings and metadata take precedence.
With no repository template, use only the headings this change needs.

Resolve the title and body language from the current user instruction, then
repository requirements, then the existing PR or supplied writing sample. When
none selects a language, use the user's language. The English instructions and
type-question labels are guidance; adapt optional headings to the resolved
language while retaining headings and metadata required by the repository.

For a new capability, lead with what the user can now do. For a fix, connect
the failure to the corrected outcome. Keep secondary benefits in proportion
to the main change. Explain enough of the cause and implementation to assess
the decision. Give each fact one home. If the template requests a reading
order, connect each entry point to a behavior or decision to check there.

For input-policy changes, account for applicable omission, null, sentinel,
default, and valid-value behavior in the comparison. Name the protected action
when order matters, such as validation before mutation or event publication.
For worked examples, read [editing examples](references/editing-examples.md)
when drafting conditional behavior or restructuring a dense body.

Summarize what happened under the relevant condition. If only a suite result
is known, report just that scope. Preserve failures and gaps that affect merge
confidence. Omit routine check inventories and counts unless they affect the
decision, help reproduce a result, or the user or repository requires them.

When counts or execution details are useful, keep their scope accurate: added
cases are not suite totals, and skipped or excluded tests did not pass. Avoid
blanket success claims that hide relevant limits. Keep full logs and evidence
provenance outside the body. For noisy results or missing checks, read the
[validation examples](references/editing-examples.md#validation-summary).

Describe meaningful persistent-state effects, including a supported recovery
path or the known unresolved constraint. Infra and hotfix changes need a concrete
rollback plan. For companion PRs, identify the contract dependency and verified
link; put required deployment order where it first affects using the change.
Keep each PR's evidence scope separate.

Write a concise outcome-oriented title using the repository's convention.

**Complete when:** the problem, behavior, cause, evidence, and merge implications
are easy to find; required template items and material type questions each have
one home; comparisons and critical order are visible in the chosen structure;
optional headings use the resolved language; the shared editing contract is
read, or the native-pass path is established.

## 3. Edit and reconcile

Select reviewer-relevant facts before the prose pass. Then call the Skill tool
with "humanizer" on the final title and body in embedded mode under the shared
editing contract, returning only the final artifact.

When no `humanizer` skill is installed or the host has no Skill tool, read the
pinned Humanizer file named in the shared reference and apply it the same way.
When the shared reference was unavailable, perform the native pass below.

Keep paragraphs focused. Remove repeated explanations, bare file inventories,
investigation chronology, decorative formatting, and empty optional sections.
Preserve the resolved language, required headings, and necessary identifiers,
commands, and links.

### Final-state self-review

Before returning or publishing even the first draft, apply the assessment
in step 2 to the complete text. If an important answer depends on the
conversation or a diff the reader has yet to open, supply the missing context
where it matters. Fix material findings now. Keep clear passages intact.

Then check the claims, paths, and scope against the latest base-to-head diff,
final implementation, and evidence. Keep conditions beside the claims they
limit so a successful example does not become a general guarantee. Remove
superseded approaches and review chronology. Retain prior behavior, migration,
compatibility, and recovery details that still affect review or operation.
For an earlier draft that survived review fixes, read
[review revisions](references/editing-examples.md#review-revisions).

Reconcile retained claims with the ledger, preserving conditions, defaults,
order, material verification limits, and merge implications. If review fixes
invalidate a check, obtain relevant evidence within the authorized scope or
report the current gap. Keep inspection, tests, and live checks distinct where
confidence depends on them; do not restore discarded operational detail.

If this pass changes substantive prose, apply the loaded editor or native pass
again and recheck the affected claims. Repeat the affected pass if the comparison
changes before delivery. Keep this audit internal unless requested.

**Complete when:** the editor or native pass ran, the text answers the
material reviewer questions, and the claims match the final comparison.
Stop when another pass would only exchange equally clear wording. Show
intermediate versions or an editing audit only when requested.

## 4. Return or publish

For a draft or revision, return the requested text edited in step 3 and flag
material unresolved inputs.

When PR creation or modification is authorized, read
[publishing](references/publish.md) for branch, scope, label, and readback checks.

**Complete when:** the requested artifact is delivered; for publishing, the
hosting service's title, body, base, head, labels, and draft state have been read
back and match the intended result, including the repository's matching type
label when one exists. Stop at the requested outcome.
