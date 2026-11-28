---
description: "Use when editing or designing src/ code: SOLID architecture rules, Protocol-based interfaces, strategy pattern for sections/elements/joints/subassemblies/mechanisms, and value-keyed caching. Required reading before any refactor of sections, elements, subassembly, frame or capacity."
applyTo: "src/**/*.py, main_multiframe.py, main.py"
---
# SOLID Architecture Rules (SLaMA_school)

Full design: [docs/architecture/target-design.md](../../docs/architecture/target-design.md). Caching rationale: [docs/architecture/caching.md](../../docs/architecture/caching.md). Status and phases: [refactor-roadmap.instructions.md](refactor-roadmap.instructions.md).

## Interfaces

- Use `typing.Protocol` for every interface. Do not add new `ABC` classes; reuse by composition, not inheritance. Add `@runtime_checkable` only where an `isinstance` check is actually needed.
- Declare data attributes in protocols as read-only `@property` so frozen dataclass fields satisfy them.
- Interface segregation: protocols are split by what consumers use, with a composite for the whole. Sections: `SectionGeometry` (height, width, depth) < `JointSection` (+ `concrete`), `SectionResponse` (moment-curvature, moment/shear capacity, plastic hinge length), composite `SectionModel`. Frames: `FrameTopology`, `FrameDimensions`, `FrameLoads`, `FrameLayout` (topology + dimensions), composite `FrameModel`. Mechanisms read subassemblies through `SubassemblyView`. `JointModel` has no `kj`; each joint derives it from `sub.node_type`.
- Type consumers against the narrowest protocol they need (measure with grep before choosing). Use the composite only when the consumer really mixes members. Do not add members to a protocol for one consumer; add a narrow protocol instead.
- Mechanisms, subassemblies and builders depend on protocols (`SectionModel` or narrower, `ElementModel`, `JointModel`, `FrameModel` or narrower, `SubassemblyProvider`/`SubassemblyView`), never on concrete classes.

## Strategy pattern

Each swappable algorithm is a strategy: a plain function when stateless; a frozen dataclass with `__call__` only when it carries parameters. Parameters (e.g. stress-block factor, `kj` values, node rotations) are fields, not globals. Module-level functions are hashable by identity, so they are valid cache keys.

| Concern | Protocol | Current implementation |
| --- | --- | --- |
| Moment-curvature | `MomentCurvatureStrategy` | `stress_block_moment_curvature` |
| M-N domain | `MNDomainStrategy` | `four_points_mn_domain` |
| Shear capacity | `ShearStrategy` | `nzsee2017_shear` |
| Plastic hinge length | `PlasticHingeStrategy` | `priestley_plastic_hinge` |
| Element moment-rotation | `MomentRotationStrategy` | `shear_interaction_moment_rotation` |
| Joint / panel zone | `JointModel` | `PrincipalStressJoint`, `ColumnBaseJoint` |
| Subassembly hierarchy | `HierarchyStrategy` | `total_hierarchy`, `average_hierarchy`, `lowest_hierarchy` |
| Subassembly stiffness | `StiffnessStrategy` | `total_stiffness`, `lowest_stiffness` |
| Frame delta-axial | `DeltaAxialStrategy` | `gentile_delta_axial` |
| Sidesway mechanism | `SideswayMechanism` | `beam_sidesway`, `column_sidesway`, `mixed_sidesway` (registered with `functools.partial` for `consider_shear_interaction`) |

- Strategies on sections receive value objects (`RCSectionData`, `Concrete`, `Steel`), not the section, so cache keys stay small.
- Adding an algorithm = one strategy function (or parameterised dataclass) + one enum value in `src/io/schemas/analysis.py` + one registry line in `src/settings.py`. Do not edit existing strategies or consumers.

## Composition root

- `AnalysisSettings` (frozen) in `src/settings.py` holds every strategy and is built once by `AnalysisSettings.from_options(options)`.
- `main_multiframe.py` and `main.py` (the composition roots; `main.py` reuses the helpers of `main_multiframe.py`) build settings and inject them into section/element/subassembly builders. Every option of the analysis YAML (algorithms, joint parameters, `mechanism`, `direction`) is resolved to a strategy or enum there (`AnalysisSettings.from_options`, `MECHANISMS[options.mechanism]`, `DIRECTIONS[options.direction]`); downstream code receives the strategy, never the option value. The command line has one argument, the analysis YAML.
- There is no global configuration file and no configuration path. Do not read files in domain modules and do not hard-code analysis choices in algorithms.
- The analysis file is loaded only by the entry points through `load_analysis` (`src/io/files.py`), which returns the validated `AnalysisOptions` (pydantic schema in `src/io/schemas/analysis.py`, `extra='forbid'`, every key optional with the reference values as defaults). They are passed down as a dependency (`AnalysisSettings.from_options`, then strategies/settings to builders). `src/settings.py` may import only `src.io.schemas.analysis` (options schema and enums) to build its registries.

## IO boundary

- `src/io/` (`schemas/`, `files.py`, `mappers.py`) is the only place that imports `pydantic` and `yaml`, and `src/io/files.py` the only module that reads files. No module outside `src/io/` imports `src.io`, except `src/settings.py` (`src.io.schemas.analysis` only). `main_multiframe.py` and `main.py` may import anything.
- Validated input reaches the domain through explicit field-by-field functions in `src/io/mappers.py`; they build frozen domain value objects (`Concrete`, `Steel`, `RCSectionData`, `FrameGeometry`, `NTC2018HazardParameters`, `FrameSections`). Never splat `__dict__`/`model_dump()`.
- `tests/functional/test_config_loading.py` enforces these rules.

## Elements and orientation

- An element has one section and a length (asymmetric end sections are not supported, by user decision). `End.I` is the start node (left/bottom), `End.J` the end node (right/top); both ends return the same section.
- Graph arcs are oriented `i_node < j_node`. Subassembly uses: left beam `End.J`, right beam `End.I`, below column `End.J`, above column `End.I`.

## Caching (must preserve)

- Strategies are pure and cache-unaware. Caching sits once per quantity, in module-level `functools.cache` helpers called by the section/element facade.
- Cache keys contain only hashable value objects: strategy (function or frozen instance), frozen data, materials, `Direction`, and inputs normalised with `round(axial, 2)` / `round(L, 2)`. Keep this rounding exactly; golden numbers depend on it.
- Never put `@cache` on instance methods or on `@property` (identity-keyed and keeps `self` alive). Use module-level caches or `functools.cached_property`.
- Result types (`MomentCurvature`, `MNDomain`, `ShearEnvelope`, `MomentRotation`, `SubHierarchy`) are frozen: cached results are shared.
- Do not add cache layers on cheap operations. In the M-N root-finding path, cache the `MNDomain` per (section, direction) and leave `np.interp` uncached.
- Elements are frozen value objects created directly by the injected `ElementFactory`; equal elements hash equal, so they share the module-level cache entries without an element collection.

## Numerical contract

- Refactors must not change numbers. Run `.venv/bin/python -m unittest discover -s tests -t .` after each step; golden data in `tests/support/golden/` must not be regenerated for a refactor.
- Known defects listed in [copilot-instructions.md](../copilot-instructions.md) are preserved unless the user approves a fix, made in a separate commit.

## Code conventions (user decisions)

- Private members use a single leading underscore (`_name`). Do not use name-mangled `__name`.
- Prefer `@dataclass` (frozen where the object is a value) over hand-written `__init__` when it does not measurably slow the hot path.
- Prefer NumPy array operations over Python loops for computations on many points (curves, domains, per-node arrays). Numerical results must stay within the regression tolerance (`compare_baseline.py` rtol 1e-9, golden data rtol 1e-6).
- `assert` states something that must be impossible if the code's assumptions hold; an `AssertionError` means a programming assumption was wrong. Every `assert` has a short comment saying which assumption guarantees it. Conditions that depend on input data or on the physical state (invalid geometry, exhausted capacity, no intersection found) raise a specific exception (`ValueError` subclass or a domain exception) instead.
- Every public module, class, function and method has an accurate docstring (purpose, Args, Returns, Raises; units where relevant: kN, m, kPa, rad).
