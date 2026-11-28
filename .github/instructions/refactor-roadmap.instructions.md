---
description: "Use when continuing the SOLID refactor of SLaMA_school: phase order, current status, open decisions that need the user's answer, and verification steps per phase."
applyTo: "src/**/*.py, main_multiframe.py, tests/**/*.py"
---
# SOLID Refactor Roadmap

Detailed write-up: [docs/refactoring/roadmap.md](../../docs/refactoring/roadmap.md). Rules: [solid-architecture.instructions.md](solid-architecture.instructions.md).

## Status

All phases are applied. Results are bit-identical to the pre-refactor code (all golden data and all 48 `Inputs/*.json` outputs, run through `Inputs/analyses/<tag>.yaml` compared with `==`).

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Section protocols, frozen result types, strategy classes, `RCSection` facade with module-level caches; `BasicSection` renamed everywhere | done |
| 2 | `AnalysisSettings.from_options` (was `from_config`), remove import-time `cfg` from `src/sections/basic_section.py`; cache miss-count test | done |
| 3 | `FrameElement` (one section, `End` enum), `MomentRotationStrategy`, elements created directly by the injected `ElementFactory` (value equality shares caches; `ElementCollection` later removed), oriented graph (arcs stored once with `i < j`, seen from both nodes) | done |
| 4 | `JointModel` strategies, frozen `Subassembly`, hierarchy/stiffness strategies sharing one core; remove `cfg` from `src/subassembly.py` and `src/capacity/damaged_slama.py`; `tests/functional/test_config_loading.py` enforces that only `src/settings.py` imports `src.io` (its options schema); `total_hierarchy` and `average_hierarchy` share one core, `lowest_hierarchy` stays separate (per-element capacities) | done |
| 5 | `FrameModel` protocol, `DeltaAxialStrategy`, `SideswayMechanism` typing, remove dead `delta_axial_ratios`; mechanism functions, `MECHANISMS` registry in `src/settings.py`, `MechanismType` in `src/enums.py` | done |
| 6 | Benchmark all `Inputs/*.json` before/after: 48 inputs in-process 0.50 s -> 0.37 s (-25%); hashing of cache keys ~13% of profiled time (upper bound, cProfile-inflated) | done |

## Per-phase checklist

1. Run the full suite before starting (`.venv/bin/python -m unittest discover -s tests -t .`) and record the result.
2. Implement only the phase scope. Rename old public names everywhere (decision 3); do not keep aliases.
3. Run the suite again; golden and pipeline tests must pass unchanged. If a `tests/support/compat.py` shim becomes a no-op, move the matching `expectedFailure` in `tests/functional/test_known_defects.py` to a normal test.
4. Update the Status table above and [docs/refactoring/roadmap.md](../../docs/refactoring/roadmap.md).

## Decisions (answered by the user)

0. The analysis YAML is loaded only by the entry points (`load_analysis` in `src/io/files.py`) and injected; only `src/settings.py` imports `src.io` (`src.io.schemas.analysis`, the option enums). The former `config.yaml`/`CONFIG_PATH`/`import_configuration` no longer exist.
1. Asymmetric elements: not supported; one section per element as today. Affects phase 3.
2. Identical subassemblies share cached results (`node` excluded from eq/hash). Affects phase 4.
3. Rename everywhere (src, tests, notebooks); no `BasicSection`, `BasicElement`, `Section.domain_MN` aliases. Affects phases 1 and 3.
4. Known defects:
   - `Subassembly.__post_init__` depth guard: fixed.
   - `get_low_stiffness` dict indexing: fixed.
   - `single_hierarchy` right-beam rotation direction: fixed.
   - `mixed_sidesway` raised for `Direction.Negative`: fixed (column bracket now follows the push direction).
