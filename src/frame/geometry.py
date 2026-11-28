"""
Frame description consumed by the frame builder.

`FrameGeometry`: vertical x coordinates `L` [m], floor heights `H` [m], floor masses `m` [t], node loads
[kN] and the column/beam section tags of each floor.

Changes from Michele's original implementation (commit 1a29efe):
- New module: replaces the pydantic `Regular2DFrameInput` (model/validation/frame_input.py) as the
  builder input; it is a plain frozen dataclass, so the frame no longer depends on the validation layer.
  The io layer maps the validated input to it.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class FrameGeometry:
    """
    Normalised frame description read by `build_regular_frame`.

    L: x coordinate of each vertical, starting from 0 [m].
    H: z coordinate of each floor, excluding the ground floor [m].
    m: mass of each floor [t].
    loads: vertical load on each node [kN].
    columns, beams: section tags per floor, indexing `FrameSections`.
    """
    L       : tuple[float, ...]
    H       : tuple[float, ...]
    m       : tuple[float, ...]
    loads   : tuple[float, ...]
    columns : tuple[tuple[int, ...], ...]
    beams   : tuple[tuple[int, ...], ...]
