# Refactoring Roadmap

Target: [../architecture/target-design.md](../architecture/target-design.md). Agent-facing status table: [../../.github/instructions/refactor-roadmap.instructions.md](../../.github/instructions/refactor-roadmap.instructions.md).

## Contract
Numerical results must not change. After every phase:

```sh
.venv/bin/python -m unittest discover -s tests -t .
```

Golden data in `tests/support/golden/` is not regenerated for a refactor. `tests/functional/pipeline` re-runs every `Inputs/*.json` against `outputs/*.json`.

## Phases

| # | Scope | Done when |
|---|---|---|
| 1 | Section protocols, frozen result types, strategy classes for moment-curvature, M-N domain, shear, plastic hinge; `RCSection` facade with module-level caches; `BasicSection` alias | Suite green; section strategies swappable without editing `RCSection` |
| 2 | `AnalysisSettings.from_config`; remove import-time `cfg` from sections; cache miss-count test | No `import_configuration` call in `src/sections/` |
| 3 | `FrameElement` with `End`, `MomentRotationStrategy`, interning `ElementCollection`, oriented graph, consistent `add_*` naming | `element_collection_api_mismatch` shim no longer applied |
| 4 | `JointModel` strategies, frozen `Subassembly`, hierarchy and stiffness strategies on one shared core; remove `cfg` from subassembly | No `import_configuration` call in `src/subassembly/` |
| 5 | `FrameModel`, `DeltaAxialStrategy`, `SidewayMechanism` typing; remove dead `delta_axial_ratios` | Mechanisms import only protocols |
| 6 | Benchmark and cache statistics for all inputs | Runtime not worse; cache overhead < ~10% |

## Status
Planned. No phase applied yet.

## Open decisions
1. **Asymmetric elements**: which end section governs shear capacity and plastic hinge length? Proposal: per end.
2. **Subassembly sharing**: exclude `node` from equality/hash so identical subassemblies share cached results?
3. **Names**: keep `BasicSection`, `BasicElement`, `Section.domain_MN` as aliases, or rename everywhere (tests, notebooks)?
4. **Known defects**: keep as-is (default) or fix in separate commits that change numbers?
   - `Subassembly.__post_init__` compares `right_beam` depth with itself.
   - `single_hierarchy` uses `counter_direction` for the right beam.
   - `get_low_stiffness` indexes `SubHierarchy` like a dict.
   - `mixed_sidesway` raises for `Direction.Negative`.
