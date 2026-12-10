"""
Hierarchy of strength strategies: which element of a subassembly yields first.

`total_hierarchy` and `average_hierarchy` compare the combined capacity of joint, columns and beams;
`lowest_hierarchy` compares every element on its own. Each returns a `SubHierarchy` (beam-equivalent moment
[kNm], rotations [rad], weakest element) and raises `NotImplementedError` for base nodes.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `total_hierarchy`, `average_hierarchy` and `single_hierarchy` in src/subassembly.py, kept
  as plain functions implementing `HierarchyStrategy` (they are stateless, so no classes); `single_hierarchy`
  is now `lowest_hierarchy`.
- Total and average were two near copies; they share `_grouped_hierarchy`, parametrised by the yielding
  rotation reduction (lowest vs mean) and by the column bracket.
- Selection by config (`sub_hierarchy`) at import time removed; the strategy is injected. `@cache` on the
  functions moved to a value-keyed cache in `Subassembly`.
- Joint rotations come from `JointModel.rotations`; elements are called with the `End` they act on.
- Bug fixed in `lowest_hierarchy` (only with sub_hierarchy 'low'): the right beam rotations were taken
  with the counter direction instead of the push direction.
- The column bracket of the average hierarchy is multiplied by the push direction, so negative pushes
  bracket the intersection on the correct side.
"""

from collections.abc import Callable
import math
from functools import partial

from src.elements.protocols import End
from src.enums import Direction, ElementType, NodeType
from src.subassembly.common import find_weakest, flip_direction
from src.subassembly.joint_drift import joint_subassembly_rotations
from src.subassembly.results import SubHierarchy
from src.subassembly.subassembly import Subassembly
from src.utils import analytical_intersection


def _lowest_rotation(first: float, second: float, count: int) -> float:
    """Combines the rotations of two elements taking the lowest (`count` is unused)."""
    return min(first, second)


def _mean_rotation(first: float, second: float, count: int) -> float:
    """Combines the rotations of two elements averaging over `count` elements."""
    return sum([first, second]) / count


def _grouped_hierarchy(sub: Subassembly,
                       direction: Direction,
                       shear_interaction: bool,
                       directional_column_bracket: bool,
                       rot_y_fill: float,
                       reduce_rot_y: Callable[[float, float, int], float]) -> SubHierarchy:
    """
    Hierarchy of strength using the combined capacity of columns and beams.
    `rot_y_fill` replaces the yielding rotation of a missing element before `reduce_rot_y`
    combines the two elements (it receives the number of elements).

    Args:
        sub: subassembly to analyse.
        direction: push direction.
        shear_interaction: account for shear in the element moment-rotation.
        directional_column_bracket: bracket the column intersection according to the
            push direction and the up/downwind position of the node.
        rot_y_fill: yielding rotation of a missing element [rad].
        reduce_rot_y: combines the yielding rotations of the two elements [rad].

    Returns:
        Hierarchy with the beam-equivalent moment [kNm] of the weakest group
        (Joint, Column or Beam) and its rotations [rad].

    Raises:
        NotImplementedError: base node does not have a hierarchy
            implementation yet (column - foundation)
    """
    if sub.node_type is NodeType.Base:
        raise NotImplementedError()

    counter_direction = flip_direction(direction)

    columns_number = (sub.above_column is not None) + 1
    beam_number = (sub.left_beam is not None) \
                  + (sub.right_beam is not None)
    conversion_factor = beam_number / columns_number

    # In total we use the sum of the elements
    def _beam_capacity(_: float) -> float:
        return 1/columns_number * sum(
            [
                sub.left_beam.moment_rotation(
                    End.J,
                    counter_direction,
                    shear_interaction=shear_interaction
                    ).mom_c
                    if sub.left_beam is not None else 0,
                sub.right_beam.moment_rotation(
                    End.I,
                    direction,
                    shear_interaction=shear_interaction
                    ).mom_c
                    if sub.right_beam is not None else 0
            ]
        )

    def _column_capacity(axial: float) -> float:
        return 1/columns_number * sum(
            [
                sub.above_column.section_at(End.I).moment_capacity(axial)
                    if sub.above_column is not None else 0,
                sub.below_column.section_at(End.J).moment_capacity(axial)
                    if sub.below_column is not None else 0,
            ]
        )

    _delta_axial_curve = partial(sub.delta_axial_moment,
                                 direction=direction)

    joint_capacity_axial = sub.axial if math.isinf(sub.joint_moment_capacity(sub.axial)) else analytical_intersection(
        sub.axial,
        function_1=sub.joint_moment_capacity,
        function_2=_delta_axial_curve
    )
    column_capacity_axial = analytical_intersection(
        sub.axial,
        function_1=_column_capacity,
        function_2=_delta_axial_curve,
        sign=direction * (int(sub.downwind) - int(sub.upwind)) if directional_column_bracket else 0    #type: ignore[reportArgumentType]
    )
    beam_capacity_axial = analytical_intersection(
        sub.axial,
        function_1=_beam_capacity,
        function_2=_delta_axial_curve
    )

    capacities = {
        # a rigid joint (`joints.model = rigid`) has infinite capacity and never governs
        ElementType.Joint: math.inf if math.isinf(sub.joint_moment_capacity(sub.axial))
        else _delta_axial_curve(joint_capacity_axial),
        ElementType.Column: _delta_axial_curve(column_capacity_axial),
        ElementType.Beam: _delta_axial_curve(beam_capacity_axial)
    }

    # Find the weakest
    weakest = find_weakest(capacities)
    # capacities always holds the joint, column and beam entries, so it is never empty
    assert weakest is not None

    # find rotations of weakest element
    if weakest == ElementType.Joint:
        # joints.rotation_reference = panel: gamma + elastic beams and columns (Pampanin et al. 2003, Eq. 2)
        rot_y, rot_c = joint_subassembly_rotations(sub, direction)
    elif weakest == ElementType.Beam:
        left = (
            sub.left_beam.moment_rotation(
                End.J,
                counter_direction,
                shear_interaction=shear_interaction
            ) if sub.left_beam is not None else None
        )
        right = (
            sub.right_beam.moment_rotation(
                End.I,
                direction,
                shear_interaction=shear_interaction
            ) if sub.right_beam is not None else None
        )
        rot_y = reduce_rot_y(
            left.rot_y if left is not None else rot_y_fill,
            right.rot_y if right is not None else rot_y_fill,
            beam_number
        )
        rot_c = min(
            left.rot_c if left is not None else 1,
            right.rot_c if right is not None else 1
        )
    elif weakest == ElementType.Column:
        above = (
            sub.above_column.moment_rotation(
                End.I,
                counter_direction,
                axial=column_capacity_axial,
                shear_interaction=shear_interaction
            ) if sub.above_column is not None else None
        )
        below = (
            sub.below_column.moment_rotation(
                End.J,
                direction,
                axial=column_capacity_axial,
                shear_interaction=shear_interaction
            ) if sub.below_column is not None else None
        )
        rot_y = reduce_rot_y(
            above.rot_y if above is not None else rot_y_fill,
            below.rot_y if below is not None else rot_y_fill,
            columns_number
        )
        rot_c = min(
            above.rot_c if above is not None else 1,
            below.rot_c if below is not None else 1
        )
    else:
        # weakest is a key of `capacities`, and the branches above cover all of them
        raise AssertionError(
            'The subassembly could not find the weakest element'
        )

    return SubHierarchy(
        beam_eq=1/conversion_factor * capacities[weakest],
        rot_y=rot_y,
        rot_c=rot_c,
        weakest=weakest
    )


def total_hierarchy(
    sub: Subassembly,
    direction: Direction = Direction.Positive,
    shear_interaction: bool = True
) -> SubHierarchy:
    """
    Combined capacity of columns and beams considering the lowest yielding rotation

    Args:
        sub: subassembly to analyse.
        direction: push direction.
        shear_interaction: account for shear in the element moment-rotation.

    Returns:
        Hierarchy with the beam-equivalent moment [kNm] of the weakest group
        (joint, columns or beams) and its rotations [rad].

    Raises:
        NotImplementedError: base node (column - foundation).
    """
    return _grouped_hierarchy(sub, direction, shear_interaction,
                              directional_column_bracket=False,
                              rot_y_fill=1,
                              reduce_rot_y=_lowest_rotation)


def average_hierarchy(
    sub: Subassembly,
    direction: Direction = Direction.Positive,
    shear_interaction: bool = True
) -> SubHierarchy:
    """
    Combined capacity of columns and beams considering the average yielding rotation

    Args:
        sub: subassembly to analyse.
        direction: push direction.
        shear_interaction: account for shear in the element moment-rotation.

    Returns:
        Hierarchy with the beam-equivalent moment [kNm] of the weakest group
        (joint, columns or beams) and its rotations [rad].

    Raises:
        NotImplementedError: base node (column - foundation).
    """
    return _grouped_hierarchy(sub, direction, shear_interaction,
                              directional_column_bracket=True,
                              rot_y_fill=0,
                              reduce_rot_y=_mean_rotation)


def lowest_hierarchy(
    sub: Subassembly,
    direction: Direction = Direction.Positive,
    shear_interaction: bool = True
) -> SubHierarchy:
    """
    Hierarchy considering the capacity of every element on its own

    Args:
        sub: subassembly to analyse.
        direction: push direction.
        shear_interaction: account for shear in the element moment-rotation.

    Returns:
        Hierarchy with the beam-equivalent moment [kNm] of the weakest element
        (joint, beam or column) and its rotations [rad].

    Raises:
        NotImplementedError: base node does not have a hierarchy
            implementation yet (column - foundation)
    """
    if sub.node_type is NodeType.Base:
        raise NotImplementedError()

    counter_direction = flip_direction(direction)

    columns_number = (sub.above_column is not None) + 1
    beam_number = (sub.left_beam is not None) \
                  + (sub.right_beam is not None)
    conversion_factor = beam_number / columns_number

    capacities = {}

    def delta_axial_curve(axial):
        return sub.delta_axial_moment(axial, direction)

    # Left Beam
    if sub.left_beam is not None:
        left_beam = sub.left_beam

        def left_beam_capacity_curve(_):
            return (
            conversion_factor * left_beam.moment_rotation(  End.J,
                counter_direction,
                shear_interaction=shear_interaction
            ).mom_c
            )
        left_beam_capacity_axial = analytical_intersection(
            sub.axial,
            left_beam_capacity_curve,
            delta_axial_curve
        )
        capacities[ElementType.LeftBeam] = delta_axial_curve(left_beam_capacity_axial)

    # Right Beam
    if sub.right_beam is not None:
        right_beam = sub.right_beam

        def right_beam_capacity_curve(_):
            return (
            conversion_factor * right_beam.moment_rotation(  End.I,
                direction,
                shear_interaction=shear_interaction
            ).mom_c
            )
        right_beam_capacity_axial = analytical_intersection(
            sub.axial,
            right_beam_capacity_curve,
            delta_axial_curve
        )
        capacities[ElementType.RightBeam] = delta_axial_curve(right_beam_capacity_axial)

    # Above Column
    axial_at_capacity: dict[ElementType, float] = {}
    if sub.above_column is not None:
        above_column = sub.above_column

        def above_column_capacity_curve(axial):
            return above_column.section_at(End.I).moment_capacity(axial)
        above_column_capacity_axial = analytical_intersection(
            sub.axial,
            above_column_capacity_curve,
            delta_axial_curve
        )
        axial_at_capacity[ElementType.AboveColumn] = above_column_capacity_axial
        capacities[ElementType.AboveColumn] = delta_axial_curve(above_column_capacity_axial)

    # Below Column
    # only the base node has no column below, and it was rejected above
    assert sub.below_column is not None
    below_column = sub.below_column

    def below_column_capacity_curve(axial):
        return below_column.section_at(End.J).moment_capacity(axial)
    below_column_capacity_axial = analytical_intersection(
        sub.axial,
        below_column_capacity_curve,
        delta_axial_curve
    )
    capacities[ElementType.BelowColumn] = delta_axial_curve(below_column_capacity_axial)

    # Joint (a rigid joint, `joints.model = rigid`, has infinite capacity and never governs)
    if math.isinf(sub.joint_moment_capacity(sub.axial)):
        capacities[ElementType.Joint] = math.inf
    else:
        joint_capacity_axial = analytical_intersection(
            sub.axial,
            sub.joint_moment_capacity,
            delta_axial_curve
        )
        capacities[ElementType.Joint] = delta_axial_curve(joint_capacity_axial)

    # Find weakest
    weakest = find_weakest(capacities)
    # the joint and below column entries are always present
    assert weakest is not None

    # find rotations of weakest element
    if weakest == ElementType.Joint:
        # joints.rotation_reference = panel: gamma + elastic beams and columns (Pampanin et al. 2003, Eq. 2)
        rot_y, rot_c = joint_subassembly_rotations(sub, direction)
    elif weakest == ElementType.LeftBeam:
        # a capacity is only stored for elements that exist
        assert sub.left_beam is not None
        mom_rot = sub.left_beam.moment_rotation(
            End.J,
            counter_direction,
            shear_interaction=shear_interaction
        )
        rot_y = mom_rot.rot_y
        rot_c = mom_rot.rot_c

    elif weakest == ElementType.RightBeam:
        assert sub.right_beam is not None  # see left beam
        mom_rot = sub.right_beam.moment_rotation(
            End.I,
            direction,
            shear_interaction=shear_interaction)
        rot_y = mom_rot.rot_y
        rot_c = mom_rot.rot_c

    elif weakest == ElementType.AboveColumn:
        assert sub.above_column is not None  # see left beam
        mom_rot = sub.above_column.moment_rotation(
            End.I,
            counter_direction,
            axial=axial_at_capacity[ElementType.AboveColumn],
            shear_interaction=shear_interaction
        )
        rot_y = mom_rot.rot_y
        rot_c = mom_rot.rot_c

    elif weakest == ElementType.BelowColumn:
        mom_rot = sub.below_column.moment_rotation(
            End.J,
            direction,
            axial=below_column_capacity_axial,
            shear_interaction=shear_interaction
        )
        rot_y = mom_rot.rot_y
        rot_c = mom_rot.rot_c

    else:
        # weakest is a key of `capacities`, and the branches above cover all of them
        raise AssertionError(
            'The subassembly could not find the weakest element'
        )
    return SubHierarchy(
        beam_eq=1/conversion_factor * capacities[weakest],
        rot_y=rot_y,
        rot_c=rot_c,
        weakest=weakest
    )
