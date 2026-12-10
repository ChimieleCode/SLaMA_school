"""
Stiffness strategies: equivalent rotational stiffness of a subassembly.

`total_stiffness` combines beams, columns and joint in series (the weakest element works in parallel with
the undamaged one); `lowest_stiffness` uses the stiffness of the weakest element from the hierarchy.
Results are in kNm/rad per beam.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `get_total_stiffness` and `get_low_stiffness` in src/subassembly.py, kept as plain
  functions implementing `StiffnessStrategy` (they are stateless, so no classes); the formulas are unchanged.
- Config read at import (`cfg.nodes.cracking_rotation`, `sub_stiffness`) removed: the cracking rotation
  comes from `sub.joint` and the strategy is injected; `@cache` moved to a value-keyed cache in
  `Subassembly`.
- Bug fixed: `get_low_stiffness` indexed the `SubHierarchy` like a dict (`['element']`, `['beam_equivalent']`,
  `['rotation_yielding']`); it now reads the attributes `weakest`, `beam_eq`, `rot_y`, computes the
  hierarchy once and for the push `direction` (the original always used the default direction).
- Elements are called with the `End` they act on; docstrings added.
"""


from src.elements.protocols import End
from src.enums import Direction
from src.subassembly.common import (
    BEAM_ELEMENTS,
    COLUMN_ELEMENTS,
    INTERNAL_NODES,
    flip_direction,
)
from src.subassembly.subassembly import Subassembly


def joint_stiffness_rotation(sub: Subassembly) -> float:
    """
    Rotation that defines the joint stiffness (joint moment capacity / rotation) in the subassembly

    `joints.backbone = trilinear`: cracking rotation (original implementation; not stated by Matteoni et al. 2023);
    `bilinear`: yield rotation of the joint, secant as for beams and columns, same backbone as the OpenSees spring.
    """
    if getattr(sub.joint, 'bilinear_backbone', False):
        return sub.joint.rotations(sub)[0]
    return sub.joint.cracking_rotation


def total_stiffness(
    sub: Subassembly,
    direction: Direction = Direction.Positive
) -> float:
    """
    Series combination of beams, columns and joint (weakest element works in parallel with undamaged one)

    Matteoni et al. (2023), COMPDYN, Eq. 1 and Fig. 4: beams in parallel, columns in parallel, both in
    series with the joint; K_sub = 1/n_beam * (1/(Kb1+Kb2) + 1/(Kc1+Kc2) + 1/(n_col*Kj))^-1. Element
    stiffness = yield moment / yield rotation of its moment-rotation. Joint stiffness = joint moment
    capacity (equivalent column moment) / joint rotation of `joint_stiffness_rotation` (cracking by
    default, original implementation; yield with `joints.backbone = bilinear`): the paper does not state it.

    Args:
        sub: subassembly to analyse.
        direction: push direction.

    Returns:
        Equivalent stiffness [kNm/rad], per beam.
    """
    counter_direction = flip_direction(direction)

    joint_rotation = joint_stiffness_rotation(sub)

    # base nodes are not supported; every other node has a column below
    assert sub.below_column is not None
    # Initialize the stifness data including joint value and lower column
    stiffnesses = {
        'beam' : 0,
        'column' : (
            sub.below_column.moment_rotation(
                End.J,
                counter_direction,
                axial=sub.axial
                ).mom_y
            / sub.below_column.moment_rotation(
                End.J,
                counter_direction,
                axial=sub.axial
            ).rot_y
        ),
        'joint' : sub.joint_moment_capacity(sub.axial)/joint_rotation
    }
    # This will be needed to convert moments from column equivalent to beam equivalent
    n_columns = 1
    n_beams = 0

    # Updates beams' stiffness factor with left beam stiffness (if present)
    if sub.left_beam is not None:
        stiffnesses['beam'] += (
            sub.left_beam.moment_rotation(End.J, counter_direction).mom_y
            / sub.left_beam.moment_rotation(End.J, counter_direction).rot_y
        )
        n_beams += 1
    # Updates beams' stiffness factor with right beam stiffness (if present)
    if sub.right_beam is not None:
        stiffnesses['beam'] += (
            sub.right_beam.moment_rotation(End.I, direction).mom_y
            / sub.right_beam.moment_rotation(End.I, direction).rot_y
        )
        n_beams += 1

    # Updates columns' stiffness factor with top column stiffness (if present)
    if sub.above_column is not None:
        stiffnesses['column'] += (
            sub.above_column.moment_rotation(
                End.I,
                direction,
                axial=sub.axial
                ).mom_y
            / sub.above_column.moment_rotation(
                End.I,
                direction,
                axial=sub.axial
                ).rot_y
        )
        n_columns += 1

    # Corrects the joint stifness accounting for the number of columns
    stiffnesses['joint'] = stiffnesses['joint'] * n_columns

    return (sum(stiff**-1 for stiff in stiffnesses.values()))**-1 * 1/n_beams


def lowest_stiffness(
    sub: Subassembly,
    direction: Direction = Direction.Positive
) -> float:
    """
    Stiffness of the weakest element is considered for columns and beams

    Args:
        sub: subassembly to analyse.
        direction: push direction.

    Returns:
        Equivalent stiffness [kNm/rad], per beam.
    """
    counter_direction = flip_direction(direction)

    joint_rotation = joint_stiffness_rotation(sub)

    stiffnesses = {
        'beam' : 0,
        'column' : 0,
        'joint' : sub.joint_moment_capacity(sub.axial)/joint_rotation
    }
    hierarchy = sub.get_hierarchy(direction)
    n_beams = 1
    if sub.node_type in INTERNAL_NODES:
        n_beams += 1

    n_columns = 1
    if sub.above_column is not None:
        n_columns += 1

    if hierarchy.weakest in BEAM_ELEMENTS:
        stiffnesses['beam'] = (
            n_beams
            * hierarchy.beam_eq
            / hierarchy.rot_y
        )
    else:
        if sub.left_beam is not None:
            stiffnesses['beam'] += (
                sub.left_beam.moment_rotation(End.J, counter_direction).mom_y
                / sub.left_beam.moment_rotation(End.J, counter_direction).rot_y
            )

        if sub.right_beam is not None:
            stiffnesses['beam'] += (
                sub.right_beam.moment_rotation(End.I, direction).mom_y
                / sub.right_beam.moment_rotation(End.I, direction).rot_y
            )

    if hierarchy.weakest in COLUMN_ELEMENTS:
        stiffnesses['column'] = (
            n_columns
            * hierarchy.beam_eq
            / hierarchy.rot_y
        )
    else:
        # base nodes are not supported; every other node has a column below
        assert sub.below_column is not None
        stiffnesses['column'] += (
            sub.below_column.moment_rotation(
                End.J,
                counter_direction,
                axial=sub.axial
            ).mom_y
            / sub.below_column.moment_rotation(
                End.J,
                counter_direction,
                axial=sub.axial
            ).rot_y
        )

        if sub.above_column is not None:
            stiffnesses['column'] += (
                sub.above_column.moment_rotation(
                    End.I,
                    direction,
                    axial=sub.axial
                ).mom_y
                / sub.above_column.moment_rotation(
                    End.I,
                    direction,
                    axial=sub.axial
                ).rot_y
            )

    stiffnesses['joint'] = stiffnesses['joint'] * n_columns

    return (n_beams * sum(stiff**-1 for stiff in stiffnesses.values()))**-1
