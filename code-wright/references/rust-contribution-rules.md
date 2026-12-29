# Rust Contribution Rules

Read this reference only when the changed target is Rust. Repository authorities override every rule below.

## Documentation And Tests

- Apply the [default phrase form](default-contribution-rules.md#comments-and-documentation) to rustdoc for fields, variants, and constants and to function and method summaries. Apply the linked Korean comment rule throughout Korean rustdoc, including multiline bodies.
- Document public modules, types, fields, variants, functions, and associated methods unless the repository deliberately uses a different public-documentation policy.
- Re-audit public documentation whenever Rust code moves or splits across files.
- When the repository uses situation/result comments above tests, place them immediately above the test's complete attribute block and avoid repeating the function name.

## Type Layout

- When fields or variants have rustdoc comments, follow the repository's blank-line convention; if none exists, separate documented members for readability.
- Order fields, variants, and associated methods by semantic group and domain or operation flow, not mechanically by name or type.
- Preserve that member order in constructors, destructuring patterns, and match arms when practical.
- Preserve drop order when reordering fields or moving statements into another block or function: fields drop in declaration order, and locals, including lock guards, drop when their scope ends. Keep lock releases, resource cleanup, and the work placed before or after them, such as wake-ups, in the same order even when another layout reads better.

## Modules And Ownership

- Prefer a directory module when a concept already has multiple responsibilities, as judged by the [split test](#splitting-a-file); do not create one only because it might grow.
- For a new or deliberately reorganized module tree, prefer `foo.rs` with children under `foo/`. An existing `foo/mod.rs` may remain when it is outside the change or deliberately required by repository convention.
- For a new or deliberately reorganized source unit-test namespace that needs private access, use one `tests.rs` in the owning module's directory, such as `foo/tests.rs` for `foo.rs`. When the tests need several files, use `tests/mod.rs` with those files beside it instead. Declare `#[cfg(test)] mod tests;` after production declarations and re-exports. This does not apply to Cargo integration-test helpers: nested helpers such as `tests/common/mod.rs` avoid direct integration-target discovery and remain appropriate.
- In a new module tree or a layout or tidy task, give the crate root and every module file with production children one of the two roles in [File roles](#file-roles). In other tasks, leave existing code where it is.
- Put private behavior on an owning type when that owner is clear. Keep a free function when it is the idiomatic local helper or the intentional API.
- A sibling module's inherent `impl` that adds a different concern triggers a [responsibility-boundary check](../SKILL.md#responsibility-boundaries). Splitting cohesive operations across child files by concern and using `#[cfg(...)]` or platform-specific `impl` blocks are normal Rust patterns.
- Declare implementation modules private by default, then choose item visibility with the steps below.

### File roles

Except for a crate root, a module file whose only child is `tests` keeps its production code and has no special role. A module file with production children is one of these:

- **Entry file.** The children are peers that own the behavior. The file holds only module documentation, `mod` declarations, deliberate re-exports, and, for a dispatcher such as a command root, the routing that selects among its children. This is the default.
- **Owner file.** The file defines one central type: its state, constructors, and short operations. Each child adds an `impl` block, a type built on that state, or one stage of the type's work. Choose this when the children need the type's private fields or methods, because a child module reaches them without a modifier. Move long operations into children, and do not let unrelated items collect in the owner.

A library crate root is always an entry file, even when its only child is `tests`. Items the language requires there, such as procedural-macro entry points, stay and delegate to a module in a line or two. A binary crate root such as `main.rs` holds only startup wiring and any top-level orchestration that repository authority assigns to it.

### Splitting a file

A layout or tidy task asks to reorganize or review how code is divided among files; a task limited to a named move or extraction is not one.

Judge a file by the concepts it holds, not by its length or by how comfortably it reads. In a layout or tidy task, run this test on every covered non-test file. Start with those longer than about 200 lines of code, not counting comments and documentation, and continue with the shorter ones: two different concepts in 60 lines still belong apart. In other tasks, run it on a changed file that is longer than about 300 such lines or that gains a new concept.

Split the file when it holds two or more parts that each:

1. have a job you can name without "and", "helpers", or "misc";
2. own something the other parts do not: state, an invariant, a protocol stage or direction, an external boundary, or a family of operations;
3. meet the rest through a few calls, or only through the central type's private state; and
4. are a different concept from the rest, or carry enough code that a reader gains from opening them alone.

Parts are different concepts when each has its own noun phrase and changes for a reason unrelated to the others; then even a few lines get their own file. A type with its methods, a table with its lookup, and the steps of one operation are one concept, so a few short methods stay with their type even when they form a family.

Typical parts are public API and configuration, decoding and encoding, connection setup and the established connection, a stream or transport adapter, input or environment validation, filtering, the main loop and its cleanup, and operation families on one store such as register, inspect, and maintain.

Being short, reading well in one file, or having a single user does not keep different concepts together. Shared private state is a reason to choose an owner file with children, not a reason to keep one long file. A type whose methods form separate families can pass the test even though every method takes `&self`.

Keep parts together when a split would divide one atomic operation or lock scope between owners, need a new step 4 modifier or a wider public API under [Item visibility](#item-visibility), or leave a part that only forwards calls. The possibility of a finer split is not a reason to make one.

In a layout or tidy task, a file that passes the test is the maintenance cost; no separate harm has to be shown. In any other task, keep the requested scope and report the split as an optional follow-up. For every tested file, record the parts considered and the verdict.

Place a new module, or in a layout or tidy task a misplaced one, inside the nearest module that contains all of its users when the dependency direction permits and no public path changes: under its only user, or in the shared parent when several children of one concept use it. A module whose `impl` block adds operations of the type's own concept belongs under the module that defines the type. A top-level module that is a layer or has its own error concept stays beside the main type even when only that type uses it; do not move the whole crate under one module. Name each module after its job. Moving code changes its module path, so check whether anything depends on default `tracing` targets, `module_path!`, or `std::any::type_name` output, then pin the old value or report the change.

### Merging files

In a layout or tidy task, run this test on each small file and on every file that a split created. After any split, run it on the new files. Merge a file into its user when all of these hold:

1. it is a fragment of the user's concept, so neither file makes sense without the other;
2. only that file uses it; and
3. the merged file still passes as one concept.

Fields, constructors, or forwarding functions that are `pub` only to connect the two files are evidence of a fragment. Being short or having one user is not enough by itself: a different concept, a public type that readers look up by name, code selected by a feature or platform, and one of several parallel siblings keep their own file. When the case is unclear, leave the files as they are.

### Item visibility

Restrict access with module boundaries first. "Minimal visibility" means the smallest reachable scope, not the narrowest-looking modifier: inside a private module, plain `pub` stays inside the crate unless a re-export or a public signature, field, or trait item exposes the item or its type. For each item, take the first step that applies:

1. **Private.** Only the defining module and its descendants use the item.
2. **Plain `pub`.** Other modules use the item, `pub` would not make it reachable from outside the crate, and no named invariant depends on keeping other crate modules out. Check re-exports and the public signatures, fields, and associated types that mention the item or its type.
3. **Move it.** Plain `pub` would widen the public API, as with an internal method or field of an exported type, or would let unrelated modules bypass that invariant. Look for a placement that needs no modifier while the right owner keeps the behavior: private in its only caller's module, `pub` on the internal type that holds the state it uses, or private with the calling modules nested under the defining one. When the callers are already siblings under one parent other than a crate root, and the item is state or an operation of one central type, that parent can become the [owner file](#file-roles) that defines that type.
4. **Restrict it.** Use `pub(super)`, `pub(crate)`, or `pub(in ...)` when the available moves would scatter an invariant, put behavior under the wrong owner, reverse a dependency, or add a wrapper or forwarding function only to remove the modifier.

For example, `Registry` is exported and holds a crate-internal `State`. A worker in a sibling module needs `is_open` and can receive `&State` instead of `&Registry`:

```rust
// Avoid: the modifier exists only because the method sits on the exported type.
impl Registry {
    pub(super) fn is_open(&self) -> bool {
        self.state.open
    }
}

// Prefer: the internal type answers for its own state.
impl State {
    pub fn is_open(&self) -> bool {
        self.open
    }
}
```

An internal constructor or method of an exported type can also move out of the `impl` block. In the type's private module, a plain `pub fn` reaches the same callers and needs no modifier:

```rust
// Avoid: the modifier exists only because the constructor sits on the exported type.
impl Error {
    pub(super) fn json(input: &[u8], source: serde_json::Error) -> Self { .. }
}

// Prefer: called as `error::json(input, source)`, which reads the same.
pub fn json(input: &[u8], source: serde_json::Error) -> Error { .. }
```

Choose the function when its call reads about as well as the method call did. Keep the restricted method when the function would only forward to another one, would leave the type's module, or would break up a chain of method calls. Judge the call sites, not the number of modifiers removed.

In **Review**, list every restricted modifier the change adds or touches, and in a layout or tidy task every one in the covered files, with its step and reason. For step 4, name the rejected move, and report each modifier that stays to the user instead of recording it only in a verdict table. A clean `clippy::redundant_pub_crate` run does not replace this check: the lint skips methods, fields, and items restricted to a nested module. When a repository enables `unreachable_pub`, it has chosen `pub(crate)` over unreachable `pub`; use that spelling wherever steps 2 and 3 say plain `pub`, and do not move an item only to exchange one modifier for another.

## Verification

- When maintaining the bundled private-unit and public-integration test-layout fixture, or auditing that fixture after a toolchain change, run the [skill-local test-layout validator](../scripts/validate_rust_test_layout.sh). Do not run it for ordinary Rust work.

Use the repository-pinned toolchain and gates. For a Rust workspace with no stricter local command, run:

```text
cargo fmt --all -- --check
cargo test --workspace
```

When `rust-toolchain.toml` pins nightly or the repository explicitly requires it, invoke the formatter with `cargo +nightly fmt --all -- --check`. Do not introduce a nightly requirement into a repository that has not chosen one.
