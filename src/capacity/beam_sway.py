"""
Beam sidesway mechanism: every beam hinges in both senses and the base columns reach their capacity.

`beam_sidesway` returns a `FrameCapacity` (displacement [m], base shear [kN], effective mass [t]).
The overturning moment [kNm] adds the base column moments to the delta axials of the beam shears,
and the frame rotations [rad] are the lowest beam yielding and ultimate rotations.

Changes from Michele's original implementation (commit 1a29efe):
- Base column moments come from the shared `base_column_capacity` helper instead of an inline loop
  with its own `assert`.
- Typed against the `SubassemblyProvider` and `FrameModel` protocols instead of `SubassemblyFactory`
  and `RegularFrame`; `FrameCapacity` is imported from `src.capacity.results`.
- Follows the new element API: explicit `End`, `shear_interaction` keyword (was
  `consider_shear_iteraction`) and the `length` property (was `get_element_lenght()`).
- The delta axials are an array indexed [floor, vertical] (was [vertical][floor]) and the
  overturning moment is a numpy dot product; the results are the same up to float rounding.
- Unused constant `G` removed.
"""
from itertools import product

import numpy as np

from src.capacity.common import base_column_capacity
from src.capacity.results import FrameCapacity
from src.elements.protocols import End
from src.enums import Direction
from src.frame.protocols import FrameModel
from src.subassembly.protocols import SubassemblyProvider


def beam_sidesway(
    sub_factory: SubassemblyProvider,
    frame: FrameModel,
    direction: Direction=Direction.Positive) -> FrameCapacity:
    """
    Computes the beam sidesway of a frame

    Every beam hinges in both senses (shear interaction neglected), so the overturning
    moment is the base column moments plus the delta axials of the beam shears. The frame
    rotations are the lowest beam yielding and ultimate rotations.

    Args:
        sub_factory (SubassemblyProvider): Subassemblly factory of the given frame
        frame (FrameModel): frame shared by subassembly_factory
        direction (Direction, optional): Direction of push. Defaults to Direction.Positive.

    Returns:
        FrameCapacity: capacity of the frame: displacement [m] at the effective height of the
        forces and base shear [kN], with the effective mass [t]
    """
    # Columns
    column_moment_capacity = [
        base_column_capacity(sub_factory, frame, vertical, direction).moment
        for vertical in range(frame.verticals)
    ]

    # Beams
    delta_axials = np.zeros((frame.floors, frame.verticals))
    yielding_rotations = []
    ultimate_rotations = []
    for vertical, floor in product(range(frame.verticals),range(frame.floors)):
        subassembly = sub_factory.get_subassembly(
            frame.get_node_id(
                floor=floor + 1,
                vertical=vertical
            )
        )

        if subassembly.left_beam is not None:
            moment_rotations = {
                'positive' : subassembly.left_beam.moment_rotation(
                    End.J,
                    direction=Direction.Positive,
                    shear_interaction=False
                ),
                'negative' : subassembly.left_beam.moment_rotation(
                    End.J,
                    direction=Direction.Negative,
                    shear_interaction=False
                )
            }
            delta_axials[floor, vertical] += direction * sum(
                moment_rotation.mom_c for moment_rotation in moment_rotations.values()
                )/subassembly.left_beam.length

            for moment_rotation in moment_rotations.values():
                yielding_rotations.append(moment_rotation.rot_y)
                ultimate_rotations.append(moment_rotation.rot_c)

        if subassembly.right_beam is not None:
            moment_rotations = {
                'positive' : subassembly.right_beam.moment_rotation(
                    End.I,
                    direction=Direction.Positive,
                    shear_interaction=False
                ),
                'negative' : subassembly.right_beam.moment_rotation(
                    End.I,
                    direction=Direction.Negative,
                    shear_interaction=False
                )
            }
            delta_axials[floor, vertical] -= direction * sum(
                moment_rotation.mom_c for moment_rotation in moment_rotations.values()
                )/subassembly.right_beam.length

            for moment_rotation in moment_rotations.values():
                yielding_rotations.append(moment_rotation.rot_y)
                ultimate_rotations.append(moment_rotation.rot_c)

    base_delta_axials = delta_axials.sum(axis=0)
    overturning_moment = (
        direction * float(np.dot(base_delta_axials, frame.get_lengths()))
        + sum(column_moment_capacity)
    )

    return FrameCapacity(
        name='Beam Sidesway',
        mass=frame.get_effective_mass(),
        base_shear=[0.] + [overturning_moment / frame.forces_effective_height] * 2,
        disp=[
            0.,
            min(yielding_rotations) * frame.forces_effective_height,
            min(ultimate_rotations) * frame.forces_effective_height
        ]
    )
