"""
Protocol of beam-column joint models.

`JointModel` gives the capacity of a joint as a column-equivalent moment [kNm], its yielding and ultimate
rotations [rad] and its cracking rotation [rad].

Changes from Michele's original implementation (commit 1a29efe):
- New module: the original `Subassembly` computed the joint capacity itself (`domain_MN`) and read the
  rotations from the config; both are now behind this interface (open/closed, dependency inversion).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.subassembly.subassembly import Subassembly


class JointModel(Protocol):
    """Capacity and rotations of a joint (panel zone) in a subassembly."""

    @property
    def cracking_rotation(self) -> float:
        """Rotation at joint cracking [rad]."""
        ...

    def moment_capacity(self, sub: Subassembly, axial: float) -> float:
        """Joint capacity expressed as column-equivalent moment [kNm] for a column axial load [kN]."""
        ...

    def rotations(self, sub: Subassembly) -> tuple[float, float]:
        """Yielding and ultimate rotations of the joint [rad]."""
        ...
