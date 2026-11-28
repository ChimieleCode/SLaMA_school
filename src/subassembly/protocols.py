"""
Protocols for the subassembly strategies and for its consumers.

`HierarchyStrategy` and `StiffnessStrategy` (injected into `Subassembly`), `SubassemblyView` (what the
sidesway mechanisms read) and `SubassemblyProvider` (what they use to get a subassembly of a node).

Changes from Michele's original implementation (commit 1a29efe):
- New module: in the original, `Subassembly.get_hierarchy`/`get_stiffness` chose a function from a dict
  keyed on the config at import time; the strategies are now injected through these interfaces.
- The mechanisms depend on the narrow views instead of the concrete `Subassembly` and factory.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.elements.protocols import ElementModel
    from src.enums import Direction
    from src.subassembly.results import SubHierarchy
    from src.subassembly.subassembly import Subassembly


class HierarchyStrategy(Protocol):
    """Computes the hierarchy of strength of a subassembly."""

    def __call__(self, sub: Subassembly, direction: Direction,
                 shear_interaction: bool) -> SubHierarchy:
        """Returns the hierarchy of `sub` for a push in `direction`."""
        ...


class StiffnessStrategy(Protocol):
    """Computes the equivalent stiffness of a subassembly."""

    def __call__(self, sub: Subassembly, direction: Direction) -> float:
        """Returns the stiffness [kNm/rad] of `sub` for a push in `direction`."""
        ...


class SubassemblyView(Protocol):
    """What the sidesway mechanisms read from a subassembly"""

    @property
    def axial(self) -> float:
        """Axial load on the node [kN]."""
        ...

    @property
    def left_beam(self) -> ElementModel | None:
        """Beam on the left of the node, if any."""
        ...

    @property
    def right_beam(self) -> ElementModel | None:
        """Beam on the right of the node, if any."""
        ...

    @property
    def above_column(self) -> ElementModel | None:
        """Column above the node, if any."""
        ...

    def get_hierarchy(self, direction: Direction = ...,
                      consider_shear_interaction: bool = ...) -> SubHierarchy:
        """Hierarchy of strength of the subassembly."""
        ...


class SubassemblyProvider(Protocol):
    """Gives the subassembly of every node."""

    def get_subassembly(self, node: int) -> SubassemblyView:
        """Returns the subassembly of a node."""
        ...
