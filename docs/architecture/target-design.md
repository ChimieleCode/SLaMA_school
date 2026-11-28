# Target Design

Goals: every swappable algorithm is a strategy, a plain function when stateless (OCP), consumers depend on protocols (DIP, ISP), each class has one job (SRP), and the value-keyed caching of today is preserved (see [caching.md](caching.md)).

```mermaid
classDiagram
    class SectionGeometry {
        <<Protocol>>
        height, width, depth
    }
    class JointSection {
        <<Protocol>>
        concrete
    }
    class SectionResponse {
        <<Protocol>>
        moment_curvature(direction, axial)
        moment_capacity(axial, direction)
        shear_capacity(L, axial)
        plastic_hinge_length(L)
    }
    class SectionModel {<<Protocol>>}
    JointSection --|> SectionGeometry
    SectionModel --|> JointSection
    SectionModel --|> SectionResponse
    class ElementModel {
        <<Protocol>>
        length
        section_at(end)
        moment_rotation(end, direction, axial, shear_interaction)
    }
    class JointModel {
        <<Protocol>>
        moment_capacity(sub, axial)
        rotations(sub)
    }
    class Subassembly
    class SubassemblyView {
        <<Protocol>>
        axial, left_beam, right_beam, above_column
        get_hierarchy(direction, consider_shear_interaction)
    }
    class FrameModel {<<Protocol>>}
    FrameModel --|> FrameTopology
    FrameModel --|> FrameDimensions
    FrameModel --|> FrameLoads
    Subassembly ..|> SubassemblyView
    SideswayMechanism ..> FrameModel
    class HierarchyStrategy {<<Protocol>>}
    class StiffnessStrategy {<<Protocol>>}
    class SideswayMechanism {<<Protocol>>}
    RCSection ..|> SectionModel
    FrameElement ..|> ElementModel
    FrameElement --> SectionModel : section
    Subassembly --> ElementModel : up to 4
    Subassembly --> JointModel
    HierarchyStrategy ..> Subassembly
    StiffnessStrategy ..> Subassembly
    SideswayMechanism ..> SubassemblyView
    RegularFrame ..|> FrameModel
```

## Proposed package layout

```
src/
  settings.py                 # AnalysisSettings + from_options (composition root)
  materials/
    protocols.py              # ConcreteModel, SteelModel
    concrete.py, steel.py     # frozen Concrete, Steel
  sections/
    protocols.py              # SectionGeometry, JointSection, SectionResponse, SectionModel + section strategy protocols
    results.py                # frozen MomentCurvature, MNDomain, ShearEnvelope
    rc_section.py             # RCSection facade + module-level caches
    models/                   # stress_block.py, four_points.py, nzsee2017.py, plastic_hinge.py
  elements/
    protocols.py              # End, ElementModel, MomentRotationStrategy, ElementFactory
    frame_element.py
    models/shear_interaction.py
  joints/
    protocols.py              # JointModel
    principal_stress.py
    column_base.py
  subassembly/
    protocols.py              # HierarchyStrategy, StiffnessStrategy, SubassemblyView, SubassemblyProvider
    subassembly.py
    factory.py
    hierarchy.py
    stiffness.py
  frame/
    protocols.py              # FrameTopology, FrameDimensions, FrameLoads, FrameLayout, FrameModel, DeltaAxialStrategy
  capacity/
    protocols.py              # SideswayMechanism
```

## Materials

`src/materials/` holds the material interfaces and their value implementations. Stresses and moduli are in kPa (`fc = 25000` is a C25), strains are dimensionless.

```python
class ConcreteModel(Protocol):      # read-only properties
    name: str; fc: float; E: float; epsilon_u: float

class SteelModel(Protocol):
    name: str; fy: float; fu: float; E: float; epsilon_y: float
```

- The protocols expose exactly the members consumers read (measured with grep). `Concrete.epsilon_0` and `Steel.epsilon_u` are stored but unused, so they are not in the protocols.
- Implementations `Concrete` and `Steel` are frozen dataclasses, hashable by value because they are part of cache keys. The names stay generic: they are parameter sets, and the constitutive behaviour (elastic branch plus rectangular stress block, elastic-perfectly-plastic steel) lives in the section strategies. `Steel.epsilon_y` is a plain property (`fy / E`), never cached.
- Section strategies, `RCSection` and `JointSection` depend on the protocols; `src/io/mappers.py` returns the implementations.
- A constitutive-law method (`stress(strain)`) is deliberately not part of the protocols until a strategy needs it.

## Sections

```python
class SectionGeometry(Protocol):
    @property
    def height(self) -> float: ...
    @property
    def width(self) -> float: ...
    @property
    def depth(self) -> float: ...

class JointSection(SectionGeometry, Protocol):
    @property
    def concrete(self) -> ConcreteModel: ...

class SectionResponse(Protocol):
    def moment_curvature(self, direction: Direction, axial: float) -> MomentCurvature: ...
    def moment_capacity(self, axial: float, direction: Direction) -> float: ...
    def shear_capacity(self, L: float, axial: float) -> ShearEnvelope: ...
    def plastic_hinge_length(self, L: float) -> float: ...

class SectionModel(JointSection, SectionResponse, Protocol): ...   # composite
```

`data`, `steel`, `section_type` and `mn_domain` are not part of any protocol (nothing outside `src/sections` reads them); they stay on `RCSection`. Elements hold the composite `SectionModel` because their consumers mix members (hierarchy and `ColumnBaseJoint` use `moment_capacity`, `PrincipalStressJoint` uses geometry and `concrete`, the moment-rotation strategy uses the response members).

```python
class MomentCurvatureStrategy(Protocol):
    def __call__(self, data: RCSectionData, c: ConcreteModel, s: SteelModel,
                 direction: Direction, axial: float) -> MomentCurvature: ...

class MNDomainStrategy(Protocol):
    def __call__(self, data: RCSectionData, c: ConcreteModel, s: SteelModel,
                 direction: Direction) -> MNDomain: ...

class ShearStrategy(Protocol):
    def __call__(self, data: RCSectionData, c: ConcreteModel, s: SteelModel,
                 L: float, axial: float) -> ShearEnvelope: ...

class PlasticHingeStrategy(Protocol):
    def __call__(self, data: RCSectionData, s: SteelModel, L: float) -> float: ...
```

- Implementations are the current functions, kept as plain functions because they are stateless: `stress_block_moment_curvature`, `four_points_mn_domain`, `nzsee2017_shear`, `priestley_plastic_hinge`. A strategy that gains parameters (e.g. the 0.8 stress-block factor) becomes a frozen dataclass with `__call__` and those fields.
- `RCSection` is a frozen dataclass with `data`, `concrete`, `steel`, `section_type` and the four strategies. Its methods normalise inputs (`round(axial, 2)`, `round(L, 2)`) and call module-level cached helpers.
- `BasicSection` and `domain_MN` are renamed everywhere (src, tests, notebooks); no aliases are kept.

## Elements

```python
class End(Enum):
    I = 'i'   # start node: left for beams, bottom for columns
    J = 'j'   # end node: right for beams, top for columns

class ElementModel(Protocol):
    @property
    def length(self) -> float: ...
    def section_at(self, end: End) -> SectionModel: ...
    def moment_rotation(self, end: End, direction: Direction, axial: float = 0.,
                        shear_interaction: bool = True) -> MomentRotation: ...
    def plastic_hinge_length(self, end: End) -> float: ...

class MomentRotationStrategy(Protocol):
    def __call__(self, element: ElementModel, end: End, direction: Direction,
                 axial: float, shear_interaction: bool) -> MomentRotation: ...

class ElementFactory(Protocol):
    def __call__(self, section: SectionModel, L: float) -> ElementModel: ...
```

- `FrameElement` is a frozen dataclass (`section`, `L`, `mr_model`). Asymmetric end sections are not supported (user decision); `section_at(end)` returns the single section for both ends.
- `shear_interaction_moment_rotation` contains the former `BasicElement.moment_rotation` branches unchanged.
- There is no element collection: `build_regular_frame` calls the injected `ElementFactory` directly, and value equality shares the module-level caches.
- Graph arcs are oriented `i_node < j_node`. A subassembly reads: left beam `End.J`, right beam `End.I`, below column `End.J`, above column `End.I`.

## Joints (panel zone)

```python
class JointModel(Protocol):
    def moment_capacity(self, sub: Subassembly, axial: float) -> float: ...   # column-equivalent moment
    def rotations(self, sub: Subassembly) -> tuple[float, float]: ...         # (rot_y, rot_c)
    @property
    def cracking_rotation(self) -> float: ...
```

- The tension `kj` is not part of the protocol: each joint derives it from `sub.node_type` (`tension_kj`, public on the concrete classes only). `Subassembly` has no `kj` field.
- `PrincipalStressJoint`: frozen, holds `kj` per node type, compression `kj`, node rotations and cracking rotation from config. Owns the shear-to-moment conversion factor now in `Subassembly._shear_moment_conversion_factor`.
- `ColumnBaseJoint`: base node, delegates to the above column's `moment_capacity`.

## Subassembly

```python
class HierarchyStrategy(Protocol):
    def __call__(self, sub: Subassembly, direction: Direction,
                 shear_interaction: bool) -> SubHierarchy: ...

class StiffnessStrategy(Protocol):
    def __call__(self, sub: Subassembly, direction: Direction) -> float: ...

class SubassemblyView(Protocol):      # what the sidesway mechanisms read
    @property
    def axial(self) -> float: ...
    @property
    def left_beam(self) -> ElementModel | None: ...
    @property
    def right_beam(self) -> ElementModel | None: ...
    @property
    def above_column(self) -> ElementModel | None: ...
    def get_hierarchy(self, direction: Direction, consider_shear_interaction: bool) -> SubHierarchy: ...

class SubassemblyProvider(Protocol):
    def get_subassembly(self, node: int) -> SubassemblyView: ...
```

Only mechanisms use the provider, so it returns the narrow view; hierarchy and stiffness strategies receive the full `Subassembly` directly. `Subassembly` itself is not split.

- `Subassembly` is frozen. `node_type`, `upwind`, `downwind` are computed by the factory and passed in; the `JointModel`, `HierarchyStrategy` and `StiffnessStrategy` are injected. `node` is excluded from equality and hash so identical subassemblies share cached results (user decision).
- `total_hierarchy` and `average_hierarchy` share one private capacity-intersection routine and differ only by the column bracket and the yielding-rotation reduction (`min` or average). `lowest_hierarchy` keeps its own body: it intersects every element separately instead of the grouped beam/column/joint capacities.

## Frame and mechanisms

```python
class FrameTopology(Protocol):
    @property
    def verticals(self) -> int: ...
    @property
    def floors(self) -> int: ...
    def get_node_id(self, floor: int, vertical: int) -> int: ...
    def get_node_count(self) -> int: ...
    def get_node_floor(self, node: int) -> int: ...
    def get_node_vertical(self, node: int) -> int: ...
    def get_node_elements(self, node: int) -> list[tuple[int, int, ElementModel]]: ...

class FrameDimensions(Protocol):
    def get_lengths(self) -> list[float]: ...
    def get_heights(self) -> list[float]: ...
    def get_interstorey_height(self, floor: int) -> float: ...
    def get_span_length(self, span: int) -> float: ...

class FrameLoads(Protocol):
    @property
    def forces_effective_height(self) -> float: ...
    def get_axial(self, node: int) -> float: ...
    def get_effective_mass(self) -> float: ...

class FrameLayout(FrameTopology, FrameDimensions, Protocol): ...    # no loads
class FrameModel(FrameLayout, FrameLoads, Protocol): ...            # composite

class DeltaAxialStrategy(Protocol):
    def __call__(self, frame: FrameLayout, node: int) -> float: ...

class SideswayMechanism(Protocol):
    def __call__(self, sub_factory: SubassemblyProvider, frame: FrameModel,
                 direction: Direction = Direction.Positive) -> FrameCapacity: ...
```

- `build_regular_frame(geometry, sections, element_factory)` receives an `ElementFactory` instead of `type[Element]`.

## Composition root

```python
@dataclass(frozen=True)
class AnalysisSettings:
    moment_curvature: MomentCurvatureStrategy
    mn_domain: MNDomainStrategy
    shear: ShearStrategy
    plastic_hinge: PlasticHingeStrategy
    moment_rotation: MomentRotationStrategy
    joint: JointModel
    base_joint: JointModel
    hierarchy: HierarchyStrategy
    stiffness: StiffnessStrategy
    delta_axial: DeltaAxialStrategy

    @classmethod
    def from_options(cls, options: AnalysisOptions) -> 'AnalysisSettings': ...
```

Each option enum (`src/io/schemas/analysis.py`) maps to a strategy through a registry dict in `src/settings.py`. Adding an algorithm = new strategy function (a frozen dataclass with `__call__` only if it carries parameters) + enum value + registry entry. `MixedSidesway` is registered as `functools.partial(mixed_sidesway, consider_shear_interaction=...)`.

All analysis configuration lives in the analysis YAML (`kind`, `input`, `output`, `analysis`), loaded by `load_analysis` in `src/io/files.py` in the entry points `main_multiframe.py` and `main.py` and validated as `AnalysisOptions`; there is no global config file. The entry points call `AnalysisSettings.from_options`, pick `MECHANISMS[options.mechanism]` and the push direction, and inject the strategies. Only `src/io/` imports pydantic and yaml and reads files, and only `src/settings.py` (and `src/io/` itself) imports `src.io`, limited to `src.io.schemas.analysis` for the option enums. Validated input is mapped to frozen domain objects by `src/io/mappers.py`. The command line takes only the analysis file.
