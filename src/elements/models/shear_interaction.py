"""
Moment-rotation strategy with shear interaction.

`shear_interaction_moment_rotation` builds the idealised moment-rotation of an element end (moments in kNm,
rotations in rad): yielding rotation phi_y * L / 6 plus plastic rotation over the plastic hinge length,
cut by the shear envelope (member shear (M_end + M_other) / L, see `member_shear.py`) when shear
degrades first. `failure` tells which mechanism governs.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `BasicElement.moment_rotation` in src/elements/basic_element.py and turned into a plain
  function implementing `MomentRotationStrategy` (it is stateless, so no class); the algorithm and its
  branches are unchanged.
- It reads section and length through `ElementModel` (`section_at(end)`, `length`) instead of private
  attributes; `consider_shear_iteraction` is renamed `shear_interaction`.
- `@cache` on the method moved to a module-level cache in `frame_element`.
- Local `shear_interaction` (the intersection point) renamed `intersection_point` to avoid shadowing.
"""

from src.elements.models.member_shear import cut_by_shear
from src.subassembly.common import flip_direction
from src.elements.protocols import ElementModel, End
from src.elements.results import MomentRotation
from src.enums import Direction, FailureType


def shear_interaction_moment_rotation(
    element: ElementModel,
    end: End,
    direction: Direction,
    axial: float,
    shear_interaction: bool
) -> MomentRotation:
    """
    Moment-rotation envelope of an element, limited by its shear capacity when requested

    Yielding rotation is phi_y * L / 6; the plastic rotation is the curvature beyond yielding
    over the plastic hinge length. The shear capacity is compared with the member shear
    (M_end + M_other) / L (`member_shear.py`) and cuts the flexural curve when shear degrades first.

    Args:
        element: member whose end hinge is analysed
        end: end of the element where the hinge forms
        direction: direction of bending (positive mean lower reinforcement is in tension)
        axial: axial load on the section [kN]
        shear_interaction: if False the shear capacity is ignored

    Returns:
        Moment-rotation envelope (moments [kNm], rotations [rad]); ``failure`` tells whether
        flexure, ductile shear or fragile shear (before yielding) governs
    """
    section = element.section_at(end)
    L = element.length

    moment_curvature = section.moment_curvature(
        direction=direction,
        axial=axial
    )
    plastic_hinge = section.plastic_hinge_length(L)

    yielding_rotation = moment_curvature.phi_y * L/6
    plastic_rotation = plastic_hinge * (moment_curvature.phi_c - moment_curvature.phi_y)

    capping_rotation = yielding_rotation + plastic_rotation

    # Ignore shear interaction, no action needed
    if not shear_interaction:
        return MomentRotation(
            mom_y=moment_curvature.mom_y,
            mom_c=moment_curvature.mom_c,
            rot_y=yielding_rotation,
            rot_c=capping_rotation,
            failure=FailureType.Moment
        )

    # Get the shear capacity
    shear_capacity = section.shear_capacity(
        L=L,
        axial=axial
    )

    flexure = MomentRotation(
        mom_y=moment_curvature.mom_y,
        mom_c=moment_curvature.mom_c,
        rot_y=yielding_rotation,
        rot_c=capping_rotation,
        failure=FailureType.Moment
    )
    shear_rotation_undamaged = yielding_rotation + (shear_capacity.duc_undamaged - 1) * plastic_hinge * moment_curvature.phi_y
    shear_rotation_residual = yielding_rotation + (shear_capacity.duc_residual - 1) * plastic_hinge * moment_curvature.phi_y
    # Shear of the member from its equilibrium, (M_end + M_other) / L, with the other end bending in the opposite
    # direction (see member_shear.py).
    other = shear_interaction_moment_rotation(element, end, flip_direction(direction), axial, False)
    capacity = [(0.0, shear_capacity.cap_undamaged), (shear_rotation_undamaged, shear_capacity.cap_undamaged),
                (shear_rotation_residual, shear_capacity.cap_residual)]
    return cut_by_shear(flexure, other, L, capacity)
