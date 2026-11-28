"""
Constants and helpers shared by the subassembly strategies.

Element and node groups (`BEAM_ELEMENTS`, `COLUMN_ELEMENTS`, `INTERNAL_NODES`), `flip_direction` and
`find_weakest`.

Changes from Michele's original implementation (commit 1a29efe):
- New module: extracted from the "Shared functions and constants" section of src/subassembly.py.
- `TOP_NODES` moved to the joint (the only user) and `get_node_rotations` was replaced by
  `JointModel.rotations`.
- `find_weakest` has a docstring with its tie-break rule (first entry wins).
"""

from src.enums import Direction, ElementType, NodeType

BEAM_ELEMENTS = (
    ElementType.Beam,
    ElementType.LeftBeam,
    ElementType.RightBeam
)
COLUMN_ELEMENTS = (
    ElementType.Column,
    ElementType.AboveColumn,
    ElementType.BelowColumn
)
INTERNAL_NODES = (
    NodeType.Internal,
    NodeType.TopInternal
)


def flip_direction(direction: Direction) -> Direction:
    """
    Returns the opposite direction to the given one
    """
    if direction == Direction.Positive:
        return Direction.Negative
    return Direction.Positive


def find_weakest(capacities: dict[ElementType, float]) -> ElementType | None:
    """
    Returns the element with the lowest capacity; the first one on ties.

    Args:
        capacities: capacity of each element [kNm].

    Returns:
        The weakest element type, or None if `capacities` is empty.
    """
    weakest = None
    for key, capacity in capacities.items():
        if weakest is None or capacity < capacities[weakest]:
            weakest = key

    return weakest
