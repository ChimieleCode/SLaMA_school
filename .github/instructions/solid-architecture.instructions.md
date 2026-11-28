---
description: "Use when editing or designing src/ or model/ code: SOLID architecture rules, Protocol-based interfaces, strategy pattern for sections/elements/joints/subassemblies/mechanisms, and value-keyed caching. Required reading before any refactor of sections, elements, subassembly, frame or capacity."
applyTo: "src/**/*.py, model/**/*.py, main_multiframe.py"
---
# SOLID Architecture Rules (SLaMA_school)

Full design: [docs/architecture/target-design.md](../../docs/architecture/target-design.md). Caching rationale: [docs/architecture/caching.md](../../docs/architecture/caching.md). Status and phases: [refactor-roadmap.instructions.md](refactor-roadmap.instructions.md).

## Interfaces
- Use `typing.Protocol` for every interface. Do not add new `ABC` classes; reuse by composition, not inheritance. Add `@runtime_checkable` only where an `isinstance` check is actually needed.
- Declare data attributes in protocols as read-only `@property` so frozen dataclass fields satisfy them.
- Mechanisms, subassemblies and builders depend on protocols (`SectionModel`, `ElementModel`, `JointModel`, `FrameModel`, `SubassemblyProvider`), never on concrete classes.

## Strategy pattern
Each swappable algorithm is a strategy: a `@dataclass(frozen=True)` with `__call__`. Parameters (e.g. stress-block factor, `kj` values, node rotations) are fields, not globals.

| Concern | Protocol | Current implementation |
|---|---|---|
| Moment-curvature | `MomentCurvatureStrategy` | `StressBlockMomentCurvature` |
| M-N domain | `MNDomainStrategy` | `FourPointsMNDomain` |
| Shear capacity | `ShearStrategy` | `NZSEE2017Shear` |
| Plastic hinge length | `PlasticHingeStrategy` | `PriestleyPlasticHinge` |
| Element moment-rotation | `MomentRotationStrategy` | `ShearInteractionMomentRotation` |
| Joint / panel zone | `JointModel` | `PrincipalStressJoint`, `ColumnBaseJoint` |
| Subassembly hierarchy | `HierarchyStrategy` | `TotalHierarchy`, `AverageHierarchy`, `LowestHierarchy` |
| Subassembly stiffness | `StiffnessStrategy` | `TotalStiffness`, `LowestStiffness` |
| Frame delta-axial | `DeltaAxialStrategy` | `GentileDeltaAxial` |
| Sidesway mechanism | `SidewayMechanism` | `beam_sidesway`, `column_sidesway`, `mixed_sidesway` |

- Strategies on sections receive value objects (`RCSectionData`, `Concrete`, `Steel`), not the section, so cache keys stay small.
- Adding an algorithm = one strategy class + one enum value in `model/config.py` + one registry line in `src/settings.py`. Do not edit existing strategies or consumers.

## Composition root
- `AnalysisSettings` (frozen) in `src/settings.py` holds every strategy instance and is built once by `AnalysisSettings.from_config(cfg)`.
- `main_multiframe.py` builds settings and injects them into section/element/subassembly builders.
- Do not read `config.yaml` at import time in domain modules. Do not hard-code config choices in algorithms.

## Elements and orientation
- An element has two end sections (`section_i`, `section_j`) and a length; `End.I` is the start node (left/bottom), `End.J` the end node (right/top). Uniform elements use the same section at both ends.
- Graph arcs are oriented `i_node < j_node`. Subassembly uses: left beam `End.J`, right beam `End.I`, below column `End.J`, above column `End.I`.

## Caching (must preserve)
- Strategies are pure and cache-unaware. Caching sits once per quantity, in module-level `functools.cache` helpers called by the section/element facade.
- Cache keys contain only hashable value objects: frozen strategy instance, frozen data, materials, `Direction`, and inputs normalised with `round(axial, 2)` / `round(L, 2)`. Keep this rounding exactly; golden numbers depend on it.
- Never put `@cache` on instance methods or on `@property` (identity-keyed and keeps `self` alive). Use module-level caches or `functools.cached_property`.
- Result types (`MomentCurvature`, `MNDomain`, `ShearEnvelope`, `MomentRotation`, `SubHierarchy`) are frozen: cached results are shared.
- Do not add cache layers on cheap operations. In the M-N root-finding path, cache the `MNDomain` per (section, direction) and leave `np.interp` uncached.
- `ElementCollection` interns elements by value (`dict[Element, Element]`); no linear `match()` scans.

## Numerical contract
- Refactors must not change numbers. Run `.venv/bin/python -m unittest discover -s tests -t .` after each step; golden data in `tests/support/golden/` must not be regenerated for a refactor.
- Known defects listed in [copilot-instructions.md](../copilot-instructions.md) are preserved unless the user approves a fix, made in a separate commit.
