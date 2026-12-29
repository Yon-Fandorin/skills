# Default Contribution Rules

Use these rules only where the consuming repository is silent. Repository-scoped authorities and `.codewright.toml` override every default below.

## Comments And Documentation

- Write comments, API documentation, and test descriptions in the language selected for each surface by governing user or repository instructions and `.codewright.toml`. Use English only for a surface with no selected language. The English example below illustrates phrasing, not a language override.
- Explain intent, constraints, or invariants concretely enough to name the subject, boundary, and deciding condition. Do not label behavior with abstract qualities.
- Use concise noun or action phrases without a final period for code comments, including line comments, and for API summaries and field or value descriptions. In non-Korean source comments, use full sentences for explanations that need more than one sentence, such as the reasoning behind a constraint. Keep detailed context in maintained documentation. Follow governing repository instructions that require full sentences. Existing sentence-form comments alone leave the phrase default in effect.
- In Korean code comments and documentation comments in source code, including docstrings, end each phrase with a noun or nominal form and omit the final period. This rule applies only to comments in source code. Avoid sentence endings such as `~합니다`, `~입니다`, `~한다`, and `~이다`, even in explanations that span several clauses or lines. Preserve every condition, exception, negation, and reason when rewriting. Include them in the phrase or give them their own lines. Use forms such as `~하면 폐기`, `~라서 유지`, and `~하지 않음` to avoid long stacks of nouns.
- Document public APIs at the level expected by the target language and repository. Avoid comments that simply restate identifiers or syntax. When a lint requires documentation for every public item, say what the name leaves open, such as units, valid ranges, what an absent value means, who produces or consumes it, or what invariant holds. If a required entry has no additional detail to convey, use the shortest accurate noun phrase. Explain semantics shared by several fields once in the type documentation. Assess the information each entry gives the reader independently of whether the lint passes.
- When code moves, update documentation and tests that name its old owner or path.

Preferred:

```rust
/// Request timeout in milliseconds
pub timeout: u64,
```

Avoid:

```rust
/// This field contains the timeout.
pub timeout: u64,
```

| Avoid | Prefer |
| --- | --- |
| `/// 이번 관측을 캐시에 게시했습니다.` | `/// 이번 관측의 캐시 게시 완료` |
| `// 다른 창의 응답이면 버린다. 새 창이 이미 열렸기 때문이다.` | `// 다른 창의 응답이면 폐기, 새 창이 이미 열린 상태` |

## Modules And Ownership

- Split files by responsibility, not line count or a one-file-per-function rule. A file has more than one responsibility when two or more parts each own different state, invariants, stages, external boundaries, or families of operations and meet through a few calls or shared private state. A language reference's split test replaces this definition when it has one.
- Before placing new behavior in an existing module family, compare the responsibilities of the entry file, nearest siblings, and shared owner. Extending an approved tree does not by itself identify the right owner.
- Keep simple branching with its dispatcher when selecting among local behaviors is the shared responsibility. Extract behavior only when it has a distinct invariant, lifecycle, or owner; do not split a short branch merely for symmetry.
- Keep a helper in the smallest existing owner that expresses its responsibility; use a function, method, type, or focused module according to the target language and repository style.
- Introduce an abstraction for a demonstrated ownership or caller cost. For a shared abstraction, compare the policy or mechanics its deletion would restore in current callers with the interface and coupling it adds. Keep independently changing policies with their owners.
- Keep module entry files focused on composition, exports, and module-level documentation when the target ecosystem uses them.
- After placement is settled, expose each item only through its intended public API boundary or actual internal consumer path. Broader internal visibility is not a substitute for correcting ownership.
- Test-only fixture helpers may live under `tests/support` when they improve scenario readability or serve multiple integration scenarios.

## Declaration Order

- Order declarations by semantic group and the reader's entrypoint-to-helper flow, using the repository's conventions. Keep a feature's related operations together; avoid inserting another feature between a read/write pair.
- Group imports, contracts, implementation, and test declarations so each region has a clear role. Tests follow the local separate-file or end-of-file convention when applicable; no single language's order is universal.
- Preserve observable ordering when moving declarations or statements, including initialization, routing, enum representations, and side effects. Formatting alone does not establish a readable order.
- Keep moved bindings before their first evaluated use; account for language-specific initialization rules.
- Return changed local values from extracted functions when callers previously observed those changes.

## Readability

Review changed code in context, following repository conventions.

- Let the formatter handle indentation and wrapping. Use blank lines sparingly between logical steps; keep related statements together.
- Use names that reveal purpose, with units where ambiguity matters. Name dense expressions when that reduces rereading; do not add intermediates or helpers solely to shorten code.
- Make the normal path easy to trace; use guard clauses when they clarify branching. Preserve short-circuiting, evaluation count/order, cleanup, and errors in any readability refactor.
- Group related fields when order is unconstrained. Preserve positional interfaces, initialization dependencies, and observable validation, schema, or serialization order.
- Read each affected file top to bottom, including nested bodies; fix concrete reading difficulties.
- Do not drive the pass with counting scripts or report counts as readability evidence.
- In files predating the branch, limit readability-only edits to order, spacing, names, and expressions unless broader changes are requested.
- Separate logical steps, completed guards or blocks, and a final return after other work with one blank line when the break helps a reader see where one step ends.
- Keep values with their guards, conditions with their actions, and construction with immediate use.
- A short body of three statements or fewer may stay compact when its statements read as one step. This is a readability judgment, not a ban: keep a blank line, such as before a final return, when it makes the flow easier to follow.
- Separate top-level declarations with one blank line unless repository tooling requires otherwise.
- Avoid numeric suffixes used only to distinguish duplicate names.
- Match function and handler names to the operation and the values they change.
- Avoid shadowing outer names when it obscures a value's source.
- Avoid comma-chained declarations of unrelated variables.
- Name behavioral thresholds and reuse them in messages without changing output; leave self-describing display literals inline.
- Preserve literal contents; do not split strings, regular expressions, or queries mid-word to meet line width.
- Unfold nested conditions with early returns or `else if`; avoid a nested function called once solely to wrap a short expression.

Keep corrections within scope. A readability finding needs a concrete reader difficulty and the smallest useful correction; treat preference-only suggestions as optional.

References: [PEP 8](https://peps.python.org/pep-0008/#a-foolish-consistency-is-the-hobgoblin-of-little-minds), [Prettier rationale](https://prettier.io/docs/rationale#empty-lines), [Google code review](https://google.github.io/eng-practices/review/reviewer/looking-for.html#complexity).

## Verification

Use the repository-pinned toolchain and repository-provided gates when present. When the repository is silent, run the formatter or style check, compile or static check, and the tests related to the change, as [Run Related Tests](tests.md#run-related-tests) describes. Do not introduce a new toolchain or project-wide gate merely to verify a scoped change.

Add the nearest compiler or linter command when the repository requires warning-free code or when the changed target is not compiled by those tests.

- For readability refactors, preserve behavior and rendered output; put discovered bug fixes in a separately named, authorized change.
