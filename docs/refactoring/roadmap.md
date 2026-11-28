# Refactoring Roadmap

Target: [../architecture/target-design.md](../architecture/target-design.md). Agent-facing status table: [../../.github/instructions/refactor-roadmap.instructions.md](../../.github/instructions/refactor-roadmap.instructions.md).

## Contract
Numerical results must not change. After every phase:

```sh
.venv/bin/python -m unittest discover -s tests -t .
```

Golden data in `tests/support/golden/` is not regenerated for a refactor. `tests/functional/pipeline` re-runs every `Inputs/analyses/<tag>.yaml` (pointing to `Inputs/<tag>.json`) against `outputs/*.json`.

## Phases

| # | Scope | Done when |
|---|---|---|
| 1 | Section protocols, frozen result types, strategies (functions) for moment-curvature, M-N domain, shear, plastic hinge; `RCSection` facade with module-level caches; `BasicSection` renamed everywhere | Suite green; section strategies swappable without editing `RCSection` |
| 2 | `AnalysisSettings.from_config` (now `from_options`); remove import-time `cfg` from sections; cache miss-count test | No `import_configuration` call in `src/sections/` |
| 3 | `FrameElement` with `End`, `MomentRotationStrategy`, elements created by the injected `ElementFactory`, oriented graph, consistent `add_*` naming | `element_collection_api_mismatch` shim no longer applied |
| 4 | `JointModel` strategies, frozen `Subassembly`, hierarchy and stiffness strategies on one shared core; remove `cfg` from subassembly and `src/capacity/damaged_slama.py` | Only the entry points load the analysis file; only `src/settings.py` imports `src.io` (its options schema); a test enforces this |
| 5 | `FrameModel`, `DeltaAxialStrategy`, `SideswayMechanism` typing; remove dead `delta_axial_ratios` | Mechanisms import only protocols |
| 6 | Benchmark and cache statistics for all inputs | Runtime not worse; cache overhead < ~10% |

## Status
All phases applied. Numbers are bit-identical to the pre-refactor code. Benchmark (48 inputs, in-process, mixed sidesway): 0.50 s before, 0.37 s after. Hashing of cache keys is ~13% of cProfile time (upper bound); caching the hash of frozen value objects is a possible follow-up.

## Decisions
0. **Configuration**: the analysis YAML is loaded only by the entry points and passed as a dependency. Domain modules never import `src.io` or read files (`src/settings.py` may import `src.io.schemas.analysis` for its registries).
1. **Asymmetric elements**: not supported. An element keeps a single section, as today.
2. **Subassembly sharing**: yes. `node` is excluded from equality and hash, so identical subassemblies share cached results.
3. **Names**: rename everywhere (src, tests, notebooks). No `BasicSection`, `BasicElement` or `Section.domain_MN` aliases are kept.
4. **Known defects**:
   - `Subassembly.__post_init__` depth guard: fixed (compares left with right beam).
   - `get_low_stiffness` dict indexing: fixed.
   - `single_hierarchy` used `counter_direction` for the right-beam rotations: fixed (golden `subassemblies.json` `low` entries regenerated).
   - `mixed_sidesway` raised for `Direction.Negative`: fixed (column bracket now follows the push direction).
