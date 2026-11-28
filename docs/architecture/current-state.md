# Current State of `src/`

## Pipeline

```mermaid
flowchart LR
    A[analysis.yaml + Inputs/tag.json] --> B[pydantic AnalysisOptions + MultiFrameInput]
    B --> C[Steel / Concrete]
    C --> D[BasicSectionCollectionBuilder -> BasicSection]
    D --> E[build_regular_frame -> RegularFrame graph of BasicElement]
    E --> F[SubassemblyFactory -> Subassembly per node]
    F --> G[beam / column / mixed sidesway]
    G --> H[FrameCapacity -> outputs/tag.json]
```

## Layers and issues

| Layer | Files | Current design | Issues |
|---|---|---|---|
| Section | `src/sections/__init__.py`, `src/sections/basic_section.py` | `Section(ABC)` + `BasicSection`. Algorithms selected by dict lookup on `cfg`, read at import time. | Depends on config file (DIP). New algorithm requires editing `BasicSection` (OCP). |
| Section caching | `src/sections/basic_section.py` | Module-level `@cache` on `analytic_moment_curvature`, `shear_NZSEE2017`, `four_points_MN_domain`, keyed on frozen `BasicSectionData`, `Concrete`, `Steel`, `direction`, `round(axial, 2)`. | None: value-keyed, shared across sections, frames and tags. Must be kept. |
| Element | `src/elements/__init__.py`, `src/elements/basic_element.py` | `BasicElement(section, L)`; `@cache` on the `moment_rotation` method. | Single section per element. Identity-keyed method cache keeps `self` alive. Shear-interaction logic hard-wired. |
| Collections (removed) | `src/collections/element_collection.py` | Dedup by linear `match()` scan; `@cache` on methods. | `match()` ignores materials. `RegularFrameBuilder` calls `add_*_element`, collection defines `add_*`. |
| Subassembly | `src/subassembly.py` | Mutable dataclass with manual `__hash__`; joint capacity inside `domain_MN`; hierarchy/stiffness module functions picked from `cfg`. | Joint formulation not swappable; `kj` and rotations from global config; three hierarchy functions are ~80% duplicated. |
| Frame | `src/frame/regular_frame.py`, `src/frame/graph.py` | `RegularFrame(Graph)` holds geometry, loads, force distribution, delta-axial. | SRP: too many responsibilities. Two delta-axial formulas, one dead (`delta_axial_ratios`). Graph arcs not oriented. |
| Mechanisms | `src/capacity/*.py` | Functions taking `SubassemblyFactory` and `RegularFrame`. | Depend on concrete classes. |

## Defects noticed during the review
These are preserved by the refactor unless the user approves a fix.
- `Subassembly.__post_init__` compares `right_beam` depth with itself, so the beam-depth check never fires.
- `single_hierarchy` uses `counter_direction` for the right beam.
- `get_low_stiffness` indexes `SubHierarchy` like a dict.
- `mixed_sidesway` raised for `Direction.Negative` (fixed: the column bracket now follows the push direction).
- Full list with tests: `tests/functional/test_known_defects.py`.
