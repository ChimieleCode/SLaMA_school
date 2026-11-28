# ADR 0002: Pure strategies with value-keyed module-level caches

**Status**: accepted (planned)

## Context
Section computations are cached with module-level `functools.cache` keyed on frozen data and materials, so results are shared across sections, frames and input tags. Elements and subassemblies use identity-keyed `@cache` on methods, which keeps objects alive and does not share equal instances.

## Decision
Strategies are pure (plain functions when stateless, frozen dataclasses when parameterised) and know nothing about caching. Each quantity has one module-level cache in the section/element/subassembly facade, keyed on the strategy instance plus frozen value objects and normalised inputs (`round(axial, 2)`, `round(L, 2)`). Results are frozen. Elements are interned by value.

## Consequences
- Equal objects share results, including new cases (asymmetric elements, equal subassemblies).
- Swapping a strategy automatically gives separate cache entries.
- Hashing cost grows with nesting depth; mitigated by caching coarse results only and, if needed, precomputed hashes. See [../architecture/caching.md](../architecture/caching.md).
