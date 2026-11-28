"""
Sidesway mechanisms of a frame whose elements are damaged by a previous peak drift
(Di Ludovico et al. 2013 modification factors). Legacy code, pending deprecation.

Contains the modification factors of joints and elements as functions of the ductility
(`joint_mod_factors`, `element_mod_factors`, `MOD_FACTORS_PLAIN_BARS`) and the two-point mechanisms
`damaged_mixed_sidesway` and `damaged_sidesway_sub_stiff` (displacement [m], base shear [kN]). Both
mechanisms are tagged `PendingDeprecationWarning` with PEP 702 `deprecated`: no current code calls them
and they are not selectable in the analysis file; the damage factors are kept for them.

Changes from Michele's original implementation (commit 1a29efe):
- Both mechanisms are tagged as pending deprecation (`typing_extensions.deprecated`).
- Ported from dict-based node capacities to `SubCapacity` fields, and from dict keys of the
  hierarchy to `SubHierarchy` fields, via the shared helpers of `common.py`;
  the module failed on those dataclasses at 1a29efe.
- The `Protocol` views `DamageSubassemblyView` and `DamageSubassemblyProvider` state what it reads
  from a subassembly (joint, element counts, stiffness) instead of depending on `SubassemblyFactory`.
- The yielding loop skipped node `verticals` (`<=` instead of `<`); removed. No numeric effect,
  the lever arm at vertical 0 is zero.
- No residual capacity raises `ExhaustedCapacityError` (a `ValueError`, with the drift and the
  rotations) instead of a bare `AssertionError`.
"""
from typing import Protocol

import numpy as np
from typing_extensions import deprecated

from src.capacity.common import (
    SubCapacity,
    base_column_capacity,
    node_capacities,
    overturning_moment,
)
from src.capacity.exceptions import ExhaustedCapacityError
from src.capacity.mixed_sidesway_correctted import StiffSubassemblyView
from src.capacity.results import FrameCapacity
from src.enums import Direction, ElementType
from src.frame.protocols import FrameModel
from src.joints.protocols import JointModel
from src.subassembly.protocols import SubassemblyProvider


class DamageSubassemblyView(StiffSubassemblyView, Protocol):
    """Subassembly read by the damaged mechanism with stiffness degradation"""

    @property
    def joint(self) -> JointModel: ...

    @property
    def beam_count(self) -> int: ...

    @property
    def column_count(self) -> int: ...


class DamageSubassemblyProvider(Protocol):
    """Provides the subassembly of a node, including what the damage model reads from it"""

    def get_subassembly(self, node: int) -> DamageSubassemblyView: ...


# Modification factors formulas
def joint_mod_factors(ductility: float) -> dict:
    """
    Computes the reduction factors K, Q, res. drift given the ductility for a joint element

    Args:
        ductility (float): ductility demand [-]

    Returns:
        dict: correction factors for damaged element: 'K' (stiffness), 'Q' (strength) and
        'res' (residual drift capacity reduction, in yielding rotations)
    """
    # Stiffness only is modified
    return {
        'K' : ductility**-1 if ductility > 1 else 1,
        'Q' : 1,
        'res' : 0
    }

def element_mod_factors(ductility: float) -> dict:
    """
    Computes the reduction factors K, Q, res. drift given the ductility for a column or beam element

    Args:
        ductility (float): ductility demand [-]

    Returns:
        dict: correction factors for damaged element: 'K' (stiffness), 'Q' (strength) and
        'res' (residual drift capacity reduction, in yielding rotations)
    """
    # Di Ludovico et al. 2013
    # K   eq 13-14
    # Q   eq 22-23
    # res eq 29-30
    return {
        'K' : 1 - (1.07 - 0.98 * ductility**-0.8) if ductility > 0.9 else 1,
        'Q' : 1 - 0.03 * (ductility - 4) if ductility > 4 else 1,
        'res' : np.polyval([0.007, 0.3, 0], (ductility - 2)) if ductility > 2 else 0
    }

# Modification factor function of each element type, for members with plain bars
MOD_FACTORS_PLAIN_BARS = {
    ElementType.Joint : joint_mod_factors,
    ElementType.Beam : element_mod_factors,
    ElementType.LeftBeam : element_mod_factors,
    ElementType.RightBeam : element_mod_factors,
    ElementType.Column : element_mod_factors,
    ElementType.AboveColumn : element_mod_factors,
    ElementType.BelowColumn : element_mod_factors,
}


@deprecated(
    'Pending deprecation: legacy damaged mixed sidesway with subassembly stiffness; no current mechanism '
    'replaces it yet, use `mixed_sidesway` (src.capacity.mixed_sway) for undamaged frames.',
    category=PendingDeprecationWarning
)
def damaged_sidesway_sub_stiff(
    sub_factory: DamageSubassemblyProvider,
    frame: FrameModel,
    drift: float,
    direction: Direction = Direction.Positive) -> FrameCapacity:
    """
    Computes the mixed sidesway of a frame with damaged elements, considering
    the stiffness of the subassemblies

    Pending deprecation: legacy mechanism.

    Args:
        sub_factory (DamageSubassemblyProvider): object that handles the subassembly creation
        frame (FrameModel): Frame data
        drift (float): peak drift of damage state [rad]
        direction (Direction, optional): Direction of push. Defaults to Direction.Positive.

    Returns:
        FrameCapacity: capacity curve of the building: displacement [m] and base shear [kN]
        at yielding and at ultimate, with the effective mass [t]

    Raises:
        ExhaustedCapacityError: the damaged yielding rotation exceeds the damaged ultimate
            rotation, i.e. the frame has no residual capacity at this drift
    """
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
            element=sub_hierarchy.weakest,
            columns=subassembly.column_count,
            beams=subassembly.beam_count
        ))

    # Modify the subassembly capacities
    for sub_id, sub_data in enumerate(sub_capacities):
        # Columns
        if sub_id < frame.verticals:
            ductility = abs(drift) / sub_data.yielding
            reduction_factors = MOD_FACTORS_PLAIN_BARS[sub_data.element](ductility)

            # Damaged columns
            sub_data.moment = reduction_factors['Q'] * sub_data.moment
            sub_data.yielding = sub_data.yielding * (reduction_factors['Q'] / reduction_factors['K'])
            sub_data.ultimate = sub_data.ultimate - sub_data.yielding * reduction_factors['res']

        # Subs
        else:
            sub_equivalent_yielding = sub_data.moment / sub_data.stiffness
            if sub_data.element == ElementType.Joint:
                element_yielding = sub_factory.get_subassembly(sub_id).joint.cracking_rotation
            else:
                element_yielding = sub_data.yielding

            # Considers the elastic deformation of other members in the subassembley
            ductility = (drift - sub_equivalent_yielding) / element_yielding + 1

            reduction_factors = MOD_FACTORS_PLAIN_BARS[sub_data.element](ductility)
            sub_data.ultimate = sub_data.ultimate - sub_data.yielding * reduction_factors['res']
            sub_data.moment = sub_data.moment * reduction_factors['Q']

            if sub_data.element == ElementType.Joint:
                sub_weak_element_stiffness = sub_data.columns * sub_data.moment / element_yielding
            else:
                sub_weak_element_stiffness = sub_data.moment / element_yielding

            stiffness_coefficent = (1 - reduction_factors['K']) / reduction_factors['K']
            sub_data.stiffness = (
                1 / sub_data.stiffness
                + sub_data.beams / sub_weak_element_stiffness * stiffness_coefficent
            )**-1

    # finds the rotations
    for sub_data in sub_capacities[frame.verticals:]:
        sub_data.new_yielding = sub_data.moment / sub_data.stiffness

    base_yielding = min(sub_capacities[sub_id].yielding for sub_id in range(frame.verticals))

    top_yield = min(
        sub_capacities[sub_id].new_yielding
        for sub_id in range(frame.verticals, frame.get_node_count())
    )

    new_yielding = min(base_yielding, top_yield)

    # scale the capacity of each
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

    if new_yielding > ultimate_frame_rotation:
        raise ExhaustedCapacityError(drift, new_yielding, ultimate_frame_rotation)

    return FrameCapacity(
        name='Damaged Mixed Sidesway',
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


@deprecated(
    'Pending deprecation: legacy damaged mixed sidesway that neglects the subassembly stiffness; no current '
    'mechanism replaces it yet, use `mixed_sidesway` (src.capacity.mixed_sway) for undamaged frames.',
    category=PendingDeprecationWarning
)
def damaged_mixed_sidesway(
    sub_factory: SubassemblyProvider,
    frame: FrameModel,
    drift: float,
    direction: Direction = Direction.Positive) -> FrameCapacity:
    """
    Computes the mixed sidesway of a frame with damaged elements (it neglects the stiffness
    of the subassemblies, see `damaged_sidesway_sub_stiff`)

    Pending deprecation: legacy mechanism.

    Args:
        sub_factory (SubassemblyProvider): object that handles the subassembly creation
        frame (FrameModel): Frame data
        drift (float): peak drift of damage state [rad]
        direction (Direction, optional): Direction of push. Defaults to Direction.Positive.

    Returns:
        FrameCapacity: capacity curve of the building: displacement [m] and base shear [kN]
        at yielding and at ultimate, with the effective mass [t]

    Raises:
        ExhaustedCapacityError: the damaged yielding rotation exceeds the damaged ultimate
            rotation, i.e. the frame has no residual capacity at this drift
    """
    sub_capacities = node_capacities(sub_factory, frame, direction)

    # Modify the subassembly capacities
    for sub_data in sub_capacities:
        ductility = abs(drift) / sub_data.yielding
        reduction_factors = MOD_FACTORS_PLAIN_BARS[sub_data.element](ductility)

        # Change Subassembly Params
        sub_data.moment = reduction_factors['Q'] * sub_data.moment
        sub_data.ultimate = sub_data.ultimate - sub_data.yielding * reduction_factors['res']
        sub_data.yielding = sub_data.yielding * (reduction_factors['Q'] / reduction_factors['K'])

    # Compute OTM using delta Axials
    total_overturning_moment = overturning_moment(
        sub_factory, frame, direction,
        [sub_data.moment for sub_data in sub_capacities]
    )

    # Define ultimate rotation as the lowest ultimate rortation of subassemblies
    ultimate_frame_rotation = min(sub_data.ultimate for sub_data in sub_capacities)
    # Define yielding rotation as the lowest yielding rotation of subassemblies
    yielding_frame_rotation = min(sub_data.yielding for sub_data in sub_capacities)

    if yielding_frame_rotation > ultimate_frame_rotation:
        raise ExhaustedCapacityError(drift, yielding_frame_rotation, ultimate_frame_rotation)

    return FrameCapacity(
        name='Damaged Mixed Sidesway',
        mass=frame.get_effective_mass(),
        base_shear=[total_overturning_moment / frame.forces_effective_height] * 2,
        disp=[
            yielding_frame_rotation * frame.forces_effective_height,
            ultimate_frame_rotation * frame.forces_effective_height
        ]
    )
