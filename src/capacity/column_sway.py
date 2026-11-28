"""
Column sidesway mechanism: soft storey at the first floor, only the base columns reach their capacity.

`column_sidesway` returns a `FrameCapacity` (displacement [m], base shear [kN], effective mass [t]).
The overturning moment [kNm] is the sum of the base column moments, the base shear divides it by half
of the total height and the displacements are read over the first interstorey height.

Changes from Michele's original implementation (commit 1a29efe):
- Base column moments and rotations come from the shared `base_column_capacity` helper instead of an
  inline loop that kept the whole moment-rotation result and had its own `assert`.
- Typed against the `SubassemblyProvider` and `FrameModel` protocols instead of `SubassemblyFactory`
  and `RegularFrame`; `FrameCapacity` is imported from `src.capacity.results`.
- Unused constant `G` removed. Results are unchanged.
"""
from src.capacity.common import base_column_capacity
from src.capacity.results import FrameCapacity
from src.enums import Direction
from src.frame.protocols import FrameModel
from src.subassembly.protocols import SubassemblyProvider


def column_sidesway(
    sub_factory: SubassemblyProvider,
    frame: FrameModel,
    direction: Direction=Direction.Positive) -> FrameCapacity:
    """
    Computes the column sidesway of a frame

    A soft-storey mechanism at the first floor: the base columns are the only elements
    that reach their capacity. The base shear is the sum of the base column moments over
    half of the total height, and the displacement is read over the first interstorey height.

    Args:
        sub_factory (SubassemblyProvider): Subassemblly factory of the given frame
        frame (FrameModel): frame shared by subassembly_factory
        direction (Direction, optional): Direction of push. Defaults to Direction.Positive.

    Returns:
        FrameCapacity: capacity of the frame: displacement [m] and base shear [kN],
        with the effective mass [t]
    """
    column_capacities = [
        base_column_capacity(sub_factory, frame, vertical, direction)
        for vertical in range(frame.verticals)
    ]

    overturning_moment = sum(column.moment for column in column_capacities)
    yielding_rotation = min(column.yielding for column in column_capacities)
    ultimate_rotation = min(column.ultimate for column in column_capacities)
    H_eff = 0.5 * frame.get_heights()[-1]

    first_floor_height = frame.get_interstorey_height(1)
    return FrameCapacity(
        name='Column Sidesway',
        mass=frame.get_effective_mass(),
        base_shear=[0.] + [overturning_moment / H_eff] * 2,
        disp=[
            0.,
            yielding_rotation * first_floor_height,
            ultimate_rotation * first_floor_height
        ]
    )
