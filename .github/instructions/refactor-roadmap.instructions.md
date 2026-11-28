---
description: "Use when continuing the SOLID refactor of SLaMA_school: phase order, current status, open decisions that need the user's answer, and verification steps per phase."
applyTo: "src/**/*.py, model/**/*.py, main_multiframe.py, tests/**/*.py"
---
# SOLID Refactor Roadmap

Detailed write-up: [docs/refactoring/roadmap.md](../../docs/refactoring/roadmap.md). Rules: [solid-architecture.instructions.md](solid-architecture.instructions.md).

## Status

Planned only. No phase applied yet. Update this section when a phase lands.

| Phase | Scope | Status |
| --- | --- | --- |
| 1 | Section protocols, frozen result types, strategy classes, `RCSection` facade with module-level caches; `BasicSection` kept as alias | not started |
| 2 | `AnalysisSettings.from_config`, remove import-time `cfg` from `src/sections/basic_section.py`; cache miss-count test | not started |
| 3 | `FrameElement` (two ends, `End` enum), `MomentRotationStrategy`, interning `ElementCollection`, oriented graph, fix `add_*_element` naming | not started |
| 4 | `JointModel` strategies, frozen `Subassembly`, hierarchy/stiffness strategies sharing one core; remove `cfg` from `src/subassembly.py` | not started |
| 5 | `FrameModel` protocol, `DeltaAxialStrategy`, `SidewayMechanism` typing, remove dead `delta_axial_ratios` | not started |
| 6 | Benchmark all `Inputs/*.json` before/after, compare `cache_info()` hits/misses, cache overhead < ~10% runtime | not started |

## Per-phase checklist

1. Run the full suite before starting (`.venv/bin/python -m unittest discover -s tests -t .`) and record the result.
2. Implement only the phase scope. Keep old public names as thin aliases until the user decides otherwise.
3. Run the suite again; golden and pipeline tests must pass unchanged. If a `tests/support/compat.py` shim becomes a no-op, move the matching `expectedFailure` in `tests/functional/test_known_defects.py` to a normal test.
4. Update the Status table above and [docs/refactoring/roadmap.md](../../docs/refactoring/roadmap.md).

## Open decisions (ask the user before the affected phase)

1. Element with different end sections: which section governs shear capacity and plastic hinge (default proposal: per end)? Affects phase 3.
2. May identical subassemblies share cached results (`node` excluded from eq/hash)? Affects phase 4.
3. Keep `BasicSection`, `BasicElement`, `Section.domain_MN` as aliases, or rename everywhere including tests and notebooks? Affects phases 1 and 3.
4. Known defects met on the way: keep as-is (default) or fix in separate commits that change numbers:
   - `Subassembly.__post_init__` compares `right_beam` depth with itself.
   - `single_hierarchy` uses `counter_direction` for the right beam.
   - `get_low_stiffness` indexes `SubHierarchy` like a dict.
   - `mixed_sidesway` raises for `Direction.Negative`.
