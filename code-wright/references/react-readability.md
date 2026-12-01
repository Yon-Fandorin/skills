# React Readability

Read when rewriting or reviewing React/TSX for reading flow.
Apply the [shared readability rules](default-contribution-rules.md#readability).
Use [TypeScript And React Code Shape](typescript-react-code-shape.md) for ownership, extraction, and request contracts.

## Components And Hooks

- Give a component its own file when it owns an independent interaction or a
  section of the UI that changes on its own. Keep small presentational parts
  together when they share a caller or form one compound component API, such
  as a dialog and its title.
- Prefer state and refs, derived values, effects, handlers, then the returned result, where dependencies permit.
- Declare effect dependencies before the effect, including callbacks used in dependency arrays.
- Check moved `useMemo` values and `const` arrow functions for reads before initialization.
- Distinguish deferred callback bodies from immediately evaluated arguments and dependency arrays.
- Preserve hook execution order across renders and keep hooks outside conditional paths.
- After imports, prefer constants, shared types, the exported component or hook, then helpers in order of first use; a component's own props type sits directly above that component.
- Let initialization dependencies and side effects override that file order.
- Keep related hooks together and apply shared grouping inside custom hooks and effect bodies.

## Types And Expressions

- Prefer direct React event types for local handlers over indirect intrinsic-prop lookups.
- Retain a derived callback type when it expresses an intended component contract.
- Use a named `XProps` type when an inline object obscures the component signature.
- Move calculations out of JSX or template literals when they hide a decision.
- Preserve when and how often extracted calculations run.
- Use `as const` only when the required type contract calls for it.

## Imports

- Use a module's public `index.ts` when importing from another feature or
  shared UI module. Give a module a public entry point when it has a cohesive
  API for outside callers. Export public components and types by name.
- Use direct imports for sibling files so they do not depend on their own index.
- Merge value and type imports from the same module when repository tooling permits.
- Preserve side-effect import order, including CSS imports.
