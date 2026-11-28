"""
Mixed sidesway mechanism: base columns and every beam-column subassembly yield together.

`mixed_sidesway` returns a `FrameCapacity` (displacement [m], base shear [kN], effective mass [t]) with
a 3-point curve. The overturning moment [kNm] adds the base column moments to the delta axials induced
by the beam shears; the frame rotations [rad] are the lowest yielding and ultimate node rotations.

Changes from Michele's original implementation (commit 1a29efe):
- The node capacities (`SubCapacity` dataclass instead of a list of dicts) and the overturning moment
  moved to `node_capacities` and `overturning_moment` in `common.py`, shared by every
  mechanism; the list was built as `[{}] * n`, now each node has its own object.
- Typed against the `SubassemblyProvider` and `FrameModel` protocols; `FrameCapacity` is imported
  from `src.capacity.results`; the unused constant `G` and the empty `capacity` dict are gone.
- `Direction.Negative` no longer fails (it raised at 1a29efe because a root-finding bracket did not
  follow the push direction); on a symmetric frame both directions give the same curve.
- Same results for `Direction.Positive`, up to float rounding of the vectorised sum.
"""
from src.capacity.common import node_capacities, overturning_moment
from src.capacity.results import FrameCapacity
from src.enums import Direction
from src.frame.protocols import FrameModel
from src.subassembly.protocols import SubassemblyProvider


def mixed_sidesway(
    sub_factory: SubassemblyProvider,
    frame: FrameModel,
    direction: Direction = Direction.Positive,
    consider_shear_interaction: bool = True) -> FrameCapacity:
    """
    Computes the mixed sidesway of a frame

    The overturning moment adds the column moments at the base to the delta axials induced
    by the beam shears of every subassembly. The frame rotations are the lowest yielding
    and ultimate rotations among the nodes.

    Args:
        sub_factory (SubassemblyProvider): object that handles the subassembly creation
        frame (FrameModel): Frame data
        direction (Direction, optional): Direction of push. Defaults to Direction.Positive.
        consider_shear_interaction (bool, optional): Whether the shear-moment interaction limits
            the element capacities. Defaults to True.

    Returns:
        FrameCapacity: capacity curve of the building: displacement [m] at the effective
        height of the forces and base shear [kN], with the effective mass [t]
    """
    sub_capacities = node_capacities(sub_factory, frame, direction, consider_shear_interaction)

    total_overturning_moment = overturning_moment(
        sub_factory, frame, direction,
        [sub_data.moment for sub_data in sub_capacities]
    )

    ultimate_frame_rotation = min(sub_data.ultimate for sub_data in sub_capacities)
    yielding_frame_rotation = min(sub_data.yielding for sub_data in sub_capacities)

    return FrameCapacity(
        name='Mixed Sidesway',
        mass=frame.get_effective_mass(),
        base_shear=[0.] + [total_overturning_moment / frame.forces_effective_height] * 2,
        disp=[
            0.,
            yielding_frame_rotation * frame.forces_effective_height,
            ultimate_frame_rotation * frame.forces_effective_height
        ]
    )
