"""
Mixed sidesway variants that reduce the base shear at yielding.

Contains the two-point mechanisms `mixed_sidesway_low_yielding` and `mixed_sidesway_sub_stiff`
(displacement [m], base shear [kN]). `mixed_sidesway_low_yielding` is tagged `PendingDeprecationWarning`
with PEP 702 `deprecated`; `mixed_sidesway_sub_stiff` (SLaMA_stiffness, Matteoni et al. 2023, Sec. 3.2) is
selectable as `mechanism: sub_stiffness_sidesway`.

Changes from Michele's original implementation (commit 1a29efe):
- Tagged as pending deprecation (`typing_extensions.deprecated` on both mechanisms): they are not
  registered in `MECHANISMS` and no current code calls them.
- `SubCapacity`, `base_column_capacity`, `node_capacities` and `overturning_moment` moved to
  `src/capacity/common.py`, shared by every current mechanism, and the mechanisms here use them. They
  replaced four copies of the same loops and the dict-based node capacities.
- Reads the results through their fields (`mom_c`, `rot_y`, `rot_c`, `beam_eq`, `rot_y`, `rot_c`,
  `weakest`) instead of dict keys such as `['beam_equivalent']`, which failed on the dataclasses
  returned by the elements and subassemblies; the mechanisms work again.
- The yielding loop skipped node `verticals` (`<=` instead of `<`); removed. No numeric effect,
  the lever arm at vertical 0 is zero.
- Typed against the `SubassemblyProvider` and `FrameModel` protocols, plus `StiffSubassemblyView`
  for the mechanisms that read the node stiffness.
"""
from typing import Protocol

from typing_extensions import deprecated

from src.capacity.common import (
    SubCapacity,
    base_column_capacity,
    node_capacities,
    overturning_moment,
)
from src.capacity.results import FrameCapacity
from src.enums import Direction
from src.frame.protocols import FrameModel
from src.subassembly.protocols import SubassemblyProvider, SubassemblyView


class StiffSubassemblyView(SubassemblyView, Protocol):
    """Subassembly read by the mechanisms that also use its equivalent stiffness"""

    def get_stiffness(self, direction: Direction = ...) -> float: ...


class StiffSubassemblyProvider(Protocol):
    """Provides the subassembly of a node, including its equivalent stiffness"""

    def get_subassembly(self, node: int) -> StiffSubassemblyView: ...


@deprecated(
    'Pending deprecation: legacy two-point mixed sidesway that scales the node moments at the lowest '
    'yielding rotation; use `mixed_sidesway` (src.capacity.mixed_sway) instead.',
    category=PendingDeprecationWarning
)
def mixed_sidesway_low_yielding(
    sub_factory: SubassemblyProvider,
    frame: FrameModel,
    direction: Direction = Direction.Positive) -> FrameCapacity:
    """
    Computes the mixed sidesway of a frame considering a lower yielding

    Pending deprecation: legacy variant, use `mixed_sidesway`.

    At the lowest yielding rotation of the nodes, the moment of every other node is scaled
    in proportion to its own yielding rotation, giving a two-point curve (yielding, ultimate).

    Args:
        sub_factory (SubassemblyProvider): object that handles the subassembly creation
        frame (FrameModel): Frame data
        direction (Direction, optional): Direction of push. Defaults to Direction.Positive.

    Returns:
        FrameCapacity: capacity curve of the building: displacement [m] and base shear [kN]
        at yielding and at ultimate, with the effective mass [t]
    """
    sub_capacities = node_capacities(sub_factory, frame, direction)

    # finds the rotations
    yielding_frame_rotation = min(sub_data.yielding for sub_data in sub_capacities)

    # scale the capacity of each
    for sub_data in sub_capacities:
        sub_data.updated_moment = yielding_frame_rotation / sub_data.yielding * sub_data.moment

    overturning_moment_ultimate = overturning_moment(
        sub_factory, frame, direction,
        [sub_data.moment for sub_data in sub_capacities]
    )
    overturning_moment_yielding = overturning_moment(
        sub_factory, frame, direction,
        [sub_data.updated_moment for sub_data in sub_capacities]
    )

    # Ultimate rotation
    ultimate_frame_rotation = min(sub_data.ultimate for sub_data in sub_capacities)

    return FrameCapacity(
        name='Mixed Sidesway Yielding',
        mass=frame.get_effective_mass(),
        base_shear=[
            overturning_moment_yielding / frame.forces_effective_height,
            overturning_moment_ultimate / frame.forces_effective_height
        ],
        disp=[
            yielding_frame_rotation * frame.forces_effective_height,
            ultimate_frame_rotation * frame.forces_effective_height
        ]
    )


def mixed_sidesway_sub_stiff(
    sub_factory: StiffSubassemblyProvider,
    frame: FrameModel,
    direction: Direction = Direction.Positive) -> FrameCapacity:
    """
    Computes the mixed sidesway considering subassembly stiffness (SLaMA_stiffness)

    Source: Matteoni M., Pedone L., D'Amore S., Pampanin S. (2023). Simplified analytical/mechanical
    procedure for the residual capacity assessment of earthquake-damaged RC frames. COMPDYN 2023,
    Sec. 3.2 and Figs. 4-5. Subassembly stiffness of Eq. 1 (strategy `subassembly.stiffness = avg`,
    `total_stiffness`); the yield rotation of each subassembly is its moment over that stiffness; the
    critical subassembly has the lowest one; at that rotation every subassembly and base column
    contributes its elastic share; the ultimate point is the classical SLaMA one.
    Selectable as `mechanism: sub_stiffness_sidesway`.

    The frame yields at the lowest of the base column yielding rotations and the
    subassembly moment-over-stiffness rotations; subassembly moments at yielding follow
    their stiffness while base columns scale with their yielding rotation.

    Args:
        sub_factory (StiffSubassemblyProvider): object that handles the subassembly creation
        frame (FrameModel): Frame data
        direction (Direction, optional): Direction of push. Defaults to Direction.Positive.

    Returns:
        FrameCapacity: capacity curve of the building: displacement [m] and base shear [kN]
        at yielding and at ultimate, with the effective mass [t]
    """
    # Columns
    sub_capacities = [
        base_column_capacity(sub_factory, frame, vertical, direction)
        for vertical in range(frame.verticals)
    ]

    # Subassemblies
    for sub_id in range(frame.verticals, frame.get_node_count()):
        subassembly = sub_factory.get_subassembly(sub_id)
        sub_hierarchy = subassembly.get_hierarchy(direction=direction)
        sub_capacities.append(SubCapacity(
            moment=sub_hierarchy.beam_eq,
            yielding=sub_hierarchy.rot_y,
            ultimate=sub_hierarchy.rot_c,
            stiffness=subassembly.get_stiffness(direction=direction),
        ))

    # finds the rotations
    for sub_capacity in sub_capacities[frame.verticals:]:
        sub_capacity.new_yielding = sub_capacity.moment / sub_capacity.stiffness

    # Yielding of base columns
    base_yielding = min(sub_capacities[sub_id].yielding for sub_id in range(frame.verticals))

    # Yielding of subs
    top_yield = min(
        sub_capacities[sub_id].new_yielding
        for sub_id in range(frame.verticals, frame.get_node_count())
    )

    new_yielding = min(base_yielding, top_yield)

    # Updates Moments
    for sub_id, sub_data in enumerate(sub_capacities):
        if sub_id < frame.verticals:
            sub_data.updated_moment = new_yielding / sub_data.yielding * sub_data.moment
            continue

        sub_data.updated_moment = new_yielding * sub_data.stiffness

    overturning_moment_ultimate = overturning_moment(
        sub_factory, frame, direction,
        [sub_data.moment for sub_data in sub_capacities]
    )
    overturning_moment_yielding = overturning_moment(
        sub_factory, frame, direction,
        [sub_data.updated_moment for sub_data in sub_capacities]
    )

    # Ultimate rotation
    ultimate_frame_rotation = min(sub_data.ultimate for sub_data in sub_capacities)

    return FrameCapacity(
        name='Mixed Sidesway Yielding',
        mass=frame.get_effective_mass(),
        base_shear=[
            overturning_moment_yielding / frame.forces_effective_height,
            overturning_moment_ultimate / frame.forces_effective_height
        ],
        disp=[
            new_yielding * frame.forces_effective_height,
            ultimate_frame_rotation * frame.forces_effective_height
        ]
    )
