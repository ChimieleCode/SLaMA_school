"""
Node-capacity helpers shared by the sidesway mechanisms.

Contains `SubCapacity` (moment [kNm], rotations [rad], stiffness [kNm/rad] of a node),
`base_column_capacity`, `node_capacities` and `overturning_moment`, used by `beam_sidesway`,
`column_sidesway` and `mixed_sidesway`.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `mixed_sidesway_correctted.py`, which is legacy now, so that the current mechanisms do not
  depend on deprecated code; the code is unchanged.
- Node capacities are `SubCapacity` dataclasses instead of dicts, and the column/hierarchy loops that
  were copied in every mechanism are the helpers `base_column_capacity` and `node_capacities`.
- The overturning moment (base moments plus delta axials of the beam shears) is the vectorised
  `overturning_moment`, replacing four copies of the same loop.
- Typed against the `SubassemblyProvider` and `FrameModel` protocols.
"""
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from src.elements.protocols import End
from src.enums import Direction, ElementType
from src.frame.protocols import FrameModel
from src.subassembly.protocols import SubassemblyProvider


@dataclass
class SubCapacity:
    """
    Mutable capacity of a node of the frame

    Moments are in kNm and rotations in rad; stiffness is the equivalent rotational
    stiffness of the subassembly in kNm/rad. `updated_moment` and `new_yielding` hold the
    values at the frame yielding; `columns` and `beams` count the elements of the subassembly.
    """
    moment: float
    yielding: float
    ultimate: float
    element: ElementType = ElementType.Column
    stiffness: float = 0.
    updated_moment: float = 0.
    new_yielding: float = 0.
    columns: int = 0
    beams: int = 0


def base_column_capacity(
    sub_factory: SubassemblyProvider,
    frame: FrameModel,
    vertical: int,
    direction: Direction,
    shear_interaction: bool = True) -> SubCapacity:
    """
    Capacity of the base column of a vertical, read at the end of its first floor

    Args:
        sub_factory (SubassemblyProvider): object that handles the subassembly creation
        frame (FrameModel): Frame data
        vertical (int): index of the vertical (0 is the leftmost)
        direction (Direction): Direction of push
        shear_interaction (bool, optional): Whether the shear-moment interaction limits the
            column rotation. Defaults to True.

    Returns:
        SubCapacity: moment [kNm], yielding and ultimate rotations [rad] of the column
    """
    subassembly = sub_factory.get_subassembly(frame.get_node_id(floor=0, vertical=vertical))
    # the node of a base vertical always has the first floor column above it by frame construction
    assert subassembly.above_column is not None

    sub_result = subassembly.above_column.moment_rotation(
        End.I,
        direction=direction,
        axial=subassembly.axial,
        shear_interaction=shear_interaction
    )
    return SubCapacity(
        moment=sub_result.mom_c,
        yielding=sub_result.rot_y,
        ultimate=sub_result.rot_c,
    )


def node_capacities(
    sub_factory: SubassemblyProvider,
    frame: FrameModel,
    direction: Direction,
    shear_interaction: bool = True) -> list[SubCapacity]:
    """
    Capacity of every node of the frame: base columns first (nodes 0..verticals-1), then the
    beam-column subassemblies read through their hierarchy

    Args:
        sub_factory (SubassemblyProvider): object that handles the subassembly creation
        frame (FrameModel): Frame data
        direction (Direction): Direction of push
        shear_interaction (bool, optional): Whether the shear-moment interaction is considered.
            Defaults to True.

    Returns:
        list[SubCapacity]: one entry per node id; moments in kNm, rotations in rad
    """
    capacities = [
        base_column_capacity(sub_factory, frame, vertical, direction, shear_interaction)
        for vertical in range(frame.verticals)
    ]
    for sub_id in range(frame.verticals, frame.get_node_count()):
        sub_hierarchy = sub_factory.get_subassembly(sub_id).get_hierarchy(
            direction=direction,
            consider_shear_interaction=shear_interaction
        )
        capacities.append(SubCapacity(
            moment=sub_hierarchy.beam_eq,
            yielding=sub_hierarchy.rot_y,
            ultimate=sub_hierarchy.rot_c,
            element=sub_hierarchy.weakest
        ))
    return capacities


def overturning_moment(
    sub_factory: SubassemblyProvider,
    frame: FrameModel,
    direction: Direction,
    moments: Sequence[float] | NDArray[np.float64]) -> float:
    """
    Overturning moment from the base column moments and the delta axials
    produced by the beam shears of every beam-column subassembly

    Args:
        sub_factory (SubassemblyProvider): object that handles the subassembly creation
        frame (FrameModel): Frame data
        direction (Direction): Direction of push
        moments (Sequence[float]): moment of each node [kNm], indexed by node id

    Returns:
        float: overturning moment at the base [kNm]
    """
    verticals = frame.verticals
    node_count = frame.get_node_count()

    # A missing beam gets an infinite span so that its shear contribution is exactly zero
    left_spans = np.full(node_count - verticals, np.inf)
    right_spans = np.full(node_count - verticals, np.inf)
    for index, sub_id in enumerate(range(verticals, node_count)):
        subassembly = sub_factory.get_subassembly(sub_id)
        if subassembly.left_beam is not None:
            left_spans[index] = subassembly.left_beam.length
        if subassembly.right_beam is not None:
            right_spans[index] = subassembly.right_beam.length

    node_moments = np.asarray(moments, dtype=float)
    padded = np.concatenate(([0.], node_moments, [0.]))
    own = node_moments[verticals:]
    left = padded[verticals:node_count]
    right = padded[verticals + 2:node_count + 2]

    delta_axials = direction * (left + own) / left_spans - direction * (right + own) / right_spans
    # one row per floor of subassemblies, one column per vertical
    base_delta_axials = delta_axials.reshape(-1, verticals).sum(axis=0)

    return direction * float(np.dot(base_delta_axials, frame.get_lengths())) + float(node_moments[:verticals].sum())
