"""
Protocols describing what consumers read from a frame.

`FrameTopology`, `FrameDimensions`, `FrameLoads` and their composites `FrameLayout` and `FrameModel`, plus
`DeltaAxialStrategy`. Lengths in m, loads in kN, masses in t.

Changes from Michele's original implementation (commit 1a29efe):
- New module: subassemblies and mechanisms used the concrete `RegularFrame`; they now depend on narrow
  interfaces (interface segregation, dependency inversion).
- `DeltaAxialStrategy` is the injection point of the former `RegularFrame.get_delta_axial`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.elements.protocols import ElementModel


class FrameTopology(Protocol):
    """Node numbering and connectivity (node id = floor * verticals + vertical)."""

    @property
    def verticals(self) -> int:
        """Number of verticals (column lines)."""
        ...

    @property
    def floors(self) -> int:
        """Number of floors, excluding the base level."""
        ...

    def get_node_id(self, floor: int, vertical: int) -> int:
        """Node id at a floor and vertical."""
        ...

    def get_node_count(self) -> int:
        """Number of nodes."""
        ...

    def get_node_floor(self, node: int) -> int:
        """Floor of a node (0 is the base level)."""
        ...

    def get_node_vertical(self, node: int) -> int:
        """Vertical of a node (0 is the leftmost)."""
        ...

    def get_node_elements(self, node: int) -> list[tuple[int, int, ElementModel]]:
        """`(node, neighbour, element)` for every element connected to a node."""
        ...


class FrameDimensions(Protocol):
    """Lengths and heights of the frame [m]."""

    def get_lengths(self) -> list[float]:
        """x coordinate of every vertical, starting from 0 [m]."""
        ...

    def get_heights(self) -> list[float]:
        """Absolute height of every floor, excluding the ground [m]."""
        ...

    def get_interstorey_height(self, floor: int) -> float:
        """Interstorey height of a storey [m]."""
        ...

    def get_span_length(self, span: int) -> float:
        """Centre-to-centre length of a span [m]."""
        ...


class FrameLoads(Protocol):
    """Vertical loads [kN] and masses [t] of the frame."""

    @property
    def forces_effective_height(self) -> float:
        """Effective height of the lateral force distribution [m]."""
        ...

    def get_axial(self, node: int) -> float:
        """Total axial force on a node [kN]."""
        ...

    def get_effective_mass(self) -> float:
        """Effective mass of the first mode [t]."""
        ...


class FrameLayout(FrameTopology, FrameDimensions, Protocol):
    """Topology and dimensions, without loads"""


class FrameModel(FrameLayout, FrameLoads, Protocol):
    """Composite: topology, dimensions and loads of a frame"""


class DeltaAxialStrategy(Protocol):
    """Axial load variation [kN] of a node per 1 kNm of column moment."""

    def __call__(self, frame: FrameLayout, node: int) -> float:
        """Returns the variation for `node` of `frame`."""
        ...
