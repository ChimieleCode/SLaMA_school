"""
Joint model of the column-foundation node.

`ColumnBaseJoint` is a frozen dataclass: the capacity of a base node is the M-N capacity of the column above
it [kNm], with fixed yielding/ultimate rotations and cracking rotation [rad] and no tension coefficient.

Changes from Michele's original implementation (commit 1a29efe):
- New module: extracted from the `NodeType.Base` branch of `Subassembly.domain_MN` (src/subassembly.py);
  the base joint is now a separate strategy chosen by the subassembly factory instead of an `if`.
- Rotations and cracking rotation are injected values instead of `cfg.nodes` read at import time.
- The base column is read through `section_at(End.I).moment_capacity` (was
  `get_section().domain_MN`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.elements.protocols import End
from src.enums import NodeType

if TYPE_CHECKING:
    from src.subassembly.subassembly import Subassembly


@dataclass(frozen=True)
class ColumnBaseJoint:
    """
    Column-foundation node: its capacity is the one of the column above.

    Args:
        rotations_limits: yielding and ultimate rotations [rad].
        cracking_rotation: rotation at joint cracking [rad].
    """
    rotations_limits: tuple[float, float]
    cracking_rotation: float

    def tension_kj(self, node_type: NodeType) -> float | None:
        """Returns None: the base has no principal-tension coefficient."""
        return None

    def moment_capacity(self, sub: Subassembly, axial: float) -> float:
        """
        Returns the moment capacity [kNm] of the column above the node.

        Args:
            sub: base subassembly.
            axial: axial load on the column [kN].
        """
        # a base node always has the first-storey column above it
        assert sub.above_column is not None
        return sub.above_column.section_at(End.I).moment_capacity(axial=axial)

    def rotations(self, sub: Subassembly) -> tuple[float, float]:
        """Returns the yielding and ultimate rotations [rad]."""
        return self.rotations_limits
