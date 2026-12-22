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

## Modules And Ownership

- Prefer a directory module when a concept already has multiple responsibilities; do not create one only because it might grow.
- For a new or deliberately reorganized module tree, prefer `foo.rs` with children under `foo/`. An existing `foo/mod.rs` may remain when it is outside the change or deliberately required by repository convention.
- For a new or deliberately reorganized source unit-test namespace that needs private access, use the owning module's `tests/mod.rs`. Declare `#[cfg(test)] mod tests;` after production declarations and re-exports. This does not apply to Cargo integration-test helpers: nested helpers such as `tests/common/mod.rs` avoid direct integration-target discovery and remain appropriate.
- Keep module entry files focused on module documentation, declarations, and deliberate re-exports regardless of which supported file layout owns the entry.
- Put private behavior on an owning type when that owner is clear. Keep a free function when it is the idiomatic local helper or the intentional API.
- A sibling module's inherent `impl` that adds a different concern triggers a [responsibility-boundary check](../SKILL.md#responsibility-boundaries). Splitting cohesive operations across child files by concern and using `#[cfg(...)]` or platform-specific `impl` blocks are normal Rust patterns.
- Declare implementation modules private by default, then choose item visibility with the steps below.

### Item visibility

Restrict access with module boundaries first. "Minimal visibility" means the smallest reachable scope, not the narrowest-looking modifier: inside a private module, plain `pub` stays inside the crate unless a re-export or a public signature, field, or trait item exposes the item or its type. For each item, take the first step that applies:

1. **Private.** Only the defining module and its descendants use the item.
2. **Plain `pub`.** Other modules use the item, `pub` would not make it reachable from outside the crate, and no named invariant depends on keeping other crate modules out. Check re-exports and the public signatures, fields, and associated types that mention the item or its type.
3. **Move it.** Plain `pub` would widen the public API, as with an internal method or field of an exported type, or would let unrelated modules bypass that invariant. Look for a placement that needs no modifier while the right owner keeps the behavior: private in its only caller's module, `pub` on the internal type that holds the state it uses, or private with the calling module nested under the defining one.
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

In **Review**, list every restricted modifier the change adds or touches with its step and reason. For step 4, name the rejected move. A clean `clippy::redundant_pub_crate` run does not replace this check: the lint skips methods, fields, and items restricted to a nested module. When a repository enables `unreachable_pub`, it has chosen `pub(crate)` over unreachable `pub`; use that spelling wherever steps 2 and 3 say plain `pub`, and do not move an item only to exchange one modifier for another.

## Verification

- When maintaining the bundled private-unit and public-integration test-layout fixture, or auditing that fixture after a toolchain change, run the [skill-local test-layout validator](../scripts/validate_rust_test_layout.sh). Do not run it for ordinary Rust work.

Use the repository-pinned toolchain and gates. For a Rust workspace with no stricter local command, run:

```text
cargo fmt --all -- --check
cargo test --workspace
```

When `rust-toolchain.toml` pins nightly or the repository explicitly requires it, invoke the formatter with `cargo +nightly fmt --all -- --check`. Do not introduce a nightly requirement into a repository that has not chosen one.
