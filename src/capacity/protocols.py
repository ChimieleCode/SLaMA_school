"""
Interface shared by the sidesway mechanisms.

`SideswayMechanism` is a callable `(sub_factory, frame, direction) -> FrameCapacity`; the curve
is in [m, kN] with its effective mass in [t].

Changes from Michele's original implementation (commit 1a29efe):
- New module: `main_multiframe.py` typed the mechanism as `Callable[..., FrameCapacity]`; this
  Protocol names the signature so that `beam_sidesway`, `MixedSidesway`, ... are interchangeable.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from src.enums import Direction

if TYPE_CHECKING:
    from src.capacity.results import FrameCapacity
    from src.frame.protocols import FrameModel
    from src.subassembly.protocols import SubassemblyProvider


class SideswayMechanism(Protocol):
    """
    Computes the capacity curve of a frame for one mechanism

    Args:
        sub_factory (SubassemblyProvider): object that handles the subassembly creation
        frame (FrameModel): Frame data
        direction (Direction, optional): Direction of push. Defaults to Direction.Positive.

    Returns:
        FrameCapacity: capacity curve of the frame [m, kN] with its effective mass [t]
    """

    def __call__(self, sub_factory: SubassemblyProvider, frame: FrameModel,
                 direction: Direction = Direction.Positive) -> FrameCapacity: ...
