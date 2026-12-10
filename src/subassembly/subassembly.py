"""
Beam-column subassembly: a node with the elements around it.

`Subassembly` is a frozen dataclass holding the elements around a node, its axial load [kN], the axial
variation per kNm of column moment, the half spans/storeys [m] and the injected joint, hierarchy and
stiffness strategies. `get_hierarchy`/`get_stiffness` call them through module-level value-keyed caches.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `Subassembly` in src/subassembly.py; now frozen, with `node` excluded from equality and hash
  (was a mutable dataclass with a hand-written `__hash__`) so identical subassemblies share cached results.
- Config read at import (`cfg`, `kj`) removed: the joint model and the hierarchy and stiffness strategies
  are injected; `node_type`, `upwind` and `downwind` are computed by the factory, not in `__post_init__`.
- `domain_MN` (joint capacity) moved to the joint models; `Subassembly.joint_moment_capacity` delegates.
- Bug fixed: the beam depth guard compared the right beam with itself (it could never fire); it now
  compares the left and right beams.
- The unequal-beam-depth check raises `UnsupportedGeometryError` (a `ValueError`) instead of
  `AssertionError`; the message says depth (was height).
- Elements are typed with `ElementModel` and read through `section_at(End...)`; docstrings added.
"""

import warnings
from dataclasses import dataclass, field
from functools import cache

from src.elements.protocols import ElementModel, End
from src.enums import Direction, ElementType, NodeType
from src.joints.protocols import JointModel
from src.subassembly.common import INTERNAL_NODES
from src.subassembly.protocols import HierarchyStrategy, StiffnessStrategy
from src.subassembly.results import SubHierarchy


class UnsupportedGeometryError(ValueError):
    """Raised when the frame geometry is outside what the node formulation supports."""


@cache
def _hierarchy(strategy: HierarchyStrategy, sub: 'Subassembly', direction: Direction,
               shear_interaction: bool) -> SubHierarchy:
    return strategy(sub, direction, shear_interaction)


@cache
def _stiffness(strategy: StiffnessStrategy, sub: 'Subassembly', direction: Direction) -> float:
    return strategy(sub, direction)


@dataclass(frozen=True)
class Subassembly:
    """
    Node with the elements around it. `node` is left out of equality and hash so that
    identical subassemblies share cached results.

    Attributes:
        node: node id in the frame.
        node_type: position of the node in the frame.
        delta_axial: axial load variation per 1 kNm of column moment [kN].
        axial: axial load on the node [kN].
        beam_length: sum of the half spans of the beams at the node [m].
        column_length: sum of the half storeys of the columns at the node [m].
        upwind: the axial load increases with the overturning moment.
        downwind: the axial load decreases with the overturning moment.
        joint: beam-column joint model.
        hierarchy: strategy computing the hierarchy of strength.
        stiffness: strategy computing the equivalent stiffness.
        left_beam, right_beam, below_column, above_column: elements at the node, if any.

    Raises:
        UnsupportedGeometryError: at an internal node, if the two beams have different depth.
    """
    node            : int = field(compare=False)
    node_type       : NodeType
    delta_axial     : float
    axial           : float
    beam_length     : float
    column_length   : float
    upwind          : bool
    downwind        : bool
    joint           : JointModel
    hierarchy       : HierarchyStrategy
    stiffness       : StiffnessStrategy
    left_beam       : ElementModel | None = None
    right_beam      : ElementModel | None = None
    below_column    : ElementModel | None = None
    above_column    : ElementModel | None = None

    def __post_init__(self) -> None:
        if self.node_type in INTERNAL_NODES:

            # internal node types are assigned only when both beams exist (find_node_type)
            assert self.right_beam is not None
            assert self.left_beam is not None

            if self.left_beam.section_at(End.J).depth != self.right_beam.section_at(End.I).depth:
                if getattr(self.joint, 'allow_unequal_beams', False):
                    # `joints.unequal_beam_depths`: the joint conversion factor
                    # uses the larger beam height and the smaller effective depth (conservative)
                    warnings.warn(f'node {self.node}: beams of different depth, the joint uses the larger '
                                  'height and the smaller effective depth', stacklevel=2)
                    return
                raise UnsupportedGeometryError(
                    'All the beams of a floor must have the same depth in order to '
                    'work with this node formulation'
                )

    # Properties

    @property
    def beam_count(self) -> int:
        """Number of beams at the node (0 to 2)."""
        return (self.right_beam is not None) + (self.left_beam is not None)

    @property
    def column_count(self) -> int:
        """Number of columns at the node (0 to 2)."""
        return (self.above_column is not None) + (self.below_column is not None)

    @property
    def _element_map(self) -> dict[ElementType, ElementModel | None]:
        return {
            ElementType.AboveColumn: self.above_column,
            ElementType.BelowColumn: self.below_column,
            ElementType.RightBeam: self.right_beam,
            ElementType.LeftBeam: self.left_beam
        }

    # Public methods
    def get_element(self, element_type: ElementType) -> ElementModel | None:
        """
        Returns the element at the given position.

        Args:
            element_type: one of AboveColumn, BelowColumn, LeftBeam, RightBeam.

        Returns:
            The element, or None if absent or if `element_type` is not a position.
        """
        return self._element_map.get(element_type)

    def joint_moment_capacity(self, axial: float) -> float:
        """
        Joint capacity as column-equivalent moment [kNm].

        Args:
            axial: axial load on the column [kN].
        """
        return self.joint.moment_capacity(self, axial)

    def delta_axial_moment(self,
                           axial: float,
                           direction: Direction = Direction.Positive) -> float:
        """
        Returns the column moment [kNm] that changes the node axial load to `axial`.

        Args:
            axial: axial load [kN].
            direction: push direction; flips the sign of the axial variation.
        """
        delta_N = (
            self.delta_axial
                if direction is Direction.Positive
                else -self.delta_axial
        )
        # No division by 0 please
        if delta_N == 0:
            delta_N = 10**-6
        return 1/-delta_N * (axial - self.axial)

    def get_hierarchy(self, direction: Direction = Direction.Positive,
                      consider_shear_interaction: bool = True) -> SubHierarchy:
        """
        Computes the hierarchy of subassembly with the injected hierarchy strategy

        Args:
            direction (Direction, optional): Direction of push.
                Defaults to Direction.Positive.
            consider_shear_interaction (bool, optional): account for shear in the
                moment-rotation of the elements. Defaults to True.

        Returns:
            SubHierarchy: hierarchy data (equivalent beam moment [kNm], rotations [rad],
                weakest element)
        """
        return _hierarchy(self.hierarchy, self, direction, consider_shear_interaction)

    def get_stiffness(self, direction: Direction = Direction.Positive) -> float:
        """
        Returns the equivalent stiffness of the subassembly with the injected stiffness strategy

        Args:
            direction (Direction, optional): Direction of push.
                Defaults to Direction.Positive.

        Returns:
            float: equivalent sub stiffness [kNm/rad]
        """
        return _stiffness(self.stiffness, self, direction)
