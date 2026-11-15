# Repository instructions

This repository owns `agents-writer`, `codebase-architecture`, `code-wright`,
`cx-tools`, `dual-agent`, `finish-task`, `pr-writer`, `project-guide`, and `skill-reviewer`. Shared prose
editing is defined in
`references/prose-editing.md`; Humanizer's upstream source
is the pinned `external/humanizer` submodule. Follow the authoring-language
convention in the root README, including examples in the artifact's language.

## Skill packages

`SKILL.md` follows the
[Agent Skills specification](https://agentskills.io/specification), and every
host reads it. `agents/openai.yaml` is UI and invocation metadata that only
[Codex](https://learn.chatgpt.com/docs/build-skills) reads;
[Claude Code](https://code.claude.com/docs/en/skills) reads `SKILL.md`
frontmatter and silently ignores fields it does not recognize. Set an
explicit-only skill in both places: `disable-model-invocation: true` in
`SKILL.md` and `policy.allow_implicit_invocation: false` in
`agents/openai.yaml`.

## Document review inventory

For documentation or skill-instruction work, maintain `docs/document-review.md`
as the current file inventory and durable review procedure. Enumerate tracked
parent files and the tracked files of each relevant submodule, including hidden
metadata, instead of relying on a remembered file count or a Hangul-only search.

Read each new, changed, or moved file's final content, resolve material findings,
and complete applicable link, metadata, or workflow checks. Recheck affected
content after further edits. Keep reusable criteria in lessons files; keep project examples, dated evaluation
results, commit-specific narratives, and task history out of public guidance.
Reusable behavioral evaluation definitions belong in the top-level `evals/`
directory; keep dated results, transcripts, and generated fixtures outside the repository.

When independent agents are requested, give each an explicit file set and keep
their edits disjoint. Reconcile their reports with the final files before the
integration verdict. A completed subtask or a matching hash alone does not
establish that its content and runtime claims are correct.

Keep external source files unchanged during local documentation work. Record
upstream checks separately from this repository's integration checks, and state
unexecuted checks without marking them as passing.
