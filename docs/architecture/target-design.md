# Target Design

Goals: every swappable algorithm is a strategy (OCP), consumers depend on protocols (DIP, ISP), each class has one job (SRP), and the value-keyed caching of today is preserved (see [caching.md](caching.md)).

```mermaid
classDiagram
    class SectionModel {
        <<Protocol>>
        moment_curvature(direction, axial)
        mn_domain(direction)
        moment_capacity(axial, direction)
        shear_capacity(L, axial)
        plastic_hinge_length(L)
    }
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
    class HierarchyStrategy {<<Protocol>>}
    class StiffnessStrategy {<<Protocol>>}
    class SidewayMechanism {<<Protocol>>}
    RCSection ..|> SectionModel
    FrameElement ..|> ElementModel
    FrameElement --> SectionModel : section_i, section_j
    Subassembly --> ElementModel : up to 4
    Subassembly --> JointModel
    HierarchyStrategy ..> Subassembly
    StiffnessStrategy ..> Subassembly
    SidewayMechanism ..> Subassembly
```

## Proposed package layout

```
src/
  settings.py                 # AnalysisSettings + from_config (composition root)
  sections/
    protocols.py              # SectionModel + section strategy protocols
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
    protocols.py              # HierarchyStrategy, StiffnessStrategy, SubassemblyProvider
    subassembly.py
    factory.py
    hierarchy.py
    stiffness.py
  frame/
    protocols.py              # FrameModel, DeltaAxialStrategy
  capacity/
    protocols.py              # SidewayMechanism
```

## Sections

```python
class SectionModel(Protocol):
    @property
    def height(self) -> float: ...
    @property
    def width(self) -> float: ...
    @property
    def depth(self) -> float: ...
    @property
    def concrete(self) -> Concrete: ...
    @property
    def steel(self) -> Steel: ...
    @property
    def section_type(self) -> SectionType: ...
    def moment_curvature(self, direction: Direction, axial: float) -> MomentCurvature: ...
    def mn_domain(self, direction: Direction) -> MNDomain: ...
    def moment_capacity(self, axial: float, direction: Direction) -> float: ...
    def shear_capacity(self, L: float, axial: float) -> ShearEnvelope: ...
    def plastic_hinge_length(self, L: float) -> float: ...

class MomentCurvatureStrategy(Protocol):
    def __call__(self, data: RCSectionData, c: Concrete, s: Steel,
                 direction: Direction, axial: float) -> MomentCurvature: ...

class MNDomainStrategy(Protocol):
    def __call__(self, data: RCSectionData, c: Concrete, s: Steel,
                 direction: Direction) -> MNDomain: ...

class ShearStrategy(Protocol):
    def __call__(self, data: RCSectionData, c: Concrete, s: Steel,
                 L: float, axial: float) -> ShearEnvelope: ...

class PlasticHingeStrategy(Protocol):
    def __call__(self, data: RCSectionData, s: Steel, L: float) -> float: ...
```

- Implementations are the current functions moved into frozen dataclasses: `StressBlockMomentCurvature`, `FourPointsMNDomain`, `NZSEE2017Shear`, `PriestleyPlasticHinge`. Parameters such as the 0.8 stress-block factor can become fields.
- `RCSection` is a frozen dataclass with `data`, `concrete`, `steel`, `section_type` and the four strategies. Its methods normalise inputs (`round(axial, 2)`, `round(L, 2)`) and call module-level cached helpers.
- `BasicSection` and `domain_MN` remain as aliases until the user decides otherwise.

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
    def __call__(self, section_i: SectionModel, section_j: SectionModel, L: float) -> ElementModel: ...
```

- `FrameElement` is a frozen dataclass (`section_i`, `section_j`, `L`, `mr_model`), with `FrameElement.uniform(section, L, mr_model)` for today's case.
- `ShearInteractionMomentRotation` contains the current `BasicElement.moment_rotation` branches unchanged.
- `ElementCollection` becomes a value-interning `dict[ElementModel, ElementModel]`.
- Graph arcs are oriented `i_node < j_node`. A subassembly reads: left beam `End.J`, right beam `End.I`, below column `End.J`, above column `End.I`.

## Joints (panel zone)

```python
class JointModel(Protocol):
    def moment_capacity(self, sub: Subassembly, axial: float) -> float: ...   # column-equivalent moment
    def rotations(self, sub: Subassembly) -> tuple[float, float]: ...         # (rot_y, rot_c)
    def cracking_rotation(self) -> float: ...
```

- `PrincipalStressJoint`: frozen, holds `kj` per node type, compression `kj`, node rotations and cracking rotation from config. Owns the shear-to-moment conversion factor now in `Subassembly._shear_moment_conversion_factor`.
- `ColumnBaseJoint`: base node, delegates to the above column's `moment_capacity`.

## Subassembly

```python
class HierarchyStrategy(Protocol):
    def __call__(self, sub: Subassembly, direction: Direction,
                 shear_interaction: bool) -> SubHierarchy: ...

class StiffnessStrategy(Protocol):
    def __call__(self, sub: Subassembly, direction: Direction) -> float: ...

class SubassemblyProvider(Protocol):
    def get_subassembly(self, node: int) -> Subassembly: ...
```

- `Subassembly` is frozen. `node_type`, `upwind`, `downwind` are computed by the factory and passed in; the `JointModel` is injected.
- `TotalHierarchy`, `AverageHierarchy`, `LowestHierarchy` share one private capacity-intersection routine and differ only by an aggregation policy and a rotation reduction (`min` or average).

## Frame and mechanisms

```python
class FrameModel(Protocol):
    @property
    def verticals(self) -> int: ...
    @property
    def floors(self) -> int: ...
    @property
    def forces_effective_height(self) -> float: ...
    def get_node_id(self, floor: int, vertical: int) -> int: ...
    def get_node_count(self) -> int: ...
    def get_lengths(self) -> list[float]: ...
    def get_heights(self) -> list[float]: ...
    def get_interstorey_height(self, floor: int) -> float: ...
    def get_effective_mass(self) -> float: ...

class DeltaAxialStrategy(Protocol):
    def __call__(self, frame: FrameModel, node: int) -> float: ...

class SidewayMechanism(Protocol):
    def __call__(self, sub_factory: SubassemblyProvider, frame: FrameModel,
                 direction: Direction = Direction.Positive) -> FrameCapacity: ...
```

- `RegularFrameBuilder` receives an `ElementFactory` instead of `type[Element]`.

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
    def from_config(cls, cfg: MNINTConfig) -> 'AnalysisSettings': ...
```

Each config enum maps to a strategy through a registry dict in `src/settings.py`. Adding an algorithm = new strategy class + enum value + registry entry.
