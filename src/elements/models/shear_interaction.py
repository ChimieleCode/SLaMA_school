"""
Moment-rotation strategy with shear interaction.

`shear_interaction_moment_rotation` builds the idealised moment-rotation of an element end (moments in kNm,
rotations in rad): yielding rotation phi_y * L / 6 plus plastic rotation over the plastic hinge length,
cut by the shear envelope (V * L / 2) when shear degrades first. `failure` tells which mechanism governs.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `BasicElement.moment_rotation` in src/elements/basic_element.py and turned into a plain
  function implementing `MomentRotationStrategy` (it is stateless, so no class); the algorithm and its
  branches are unchanged.
- It reads section and length through `ElementModel` (`section_at(end)`, `length`) instead of private
  attributes; `consider_shear_iteraction` is renamed `shear_interaction`.
- `@cache` on the method moved to a module-level cache in `frame_element`.
- Local `shear_interaction` (the intersection point) renamed `intersection_point` to avoid shadowing.
"""

from src.elements.protocols import ElementModel, End
from src.elements.results import MomentRotation
from src.enums import Direction, FailureType
from src.utils import intersection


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
    over the plastic hinge length. The shear capacity is converted to a moment with V * L / 2
    (double curvature) and the resulting envelope cuts the flexural curve when shear degrades first.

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

    # Compute the envelope in terms of moment-rotation
    shear_moment_cap_undamaged = shear_capacity.cap_undamaged * L/2
    shear_moment_cap_residual = shear_capacity.cap_residual * L/2

    shear_rotation_undamaged = yielding_rotation + (shear_capacity.duc_undamaged - 1) * plastic_hinge * moment_curvature.phi_y
    shear_rotation_residual = yielding_rotation + (shear_capacity.duc_residual - 1) * plastic_hinge * moment_curvature.phi_y

    # Residual capacity shear is higher than maximum capacity of section, no shear interaction
    if shear_moment_cap_residual >= moment_curvature.mom_c:
        return MomentRotation(
            mom_y=moment_curvature.mom_y,
            mom_c=moment_curvature.mom_c,
            rot_y=yielding_rotation,
            rot_c=capping_rotation,
            failure=FailureType.Moment
        )

    # The elastic strength of section is higher than the elastic capacity in shear
    # Shear interaction in elastic loading
    if shear_moment_cap_undamaged <= moment_curvature.mom_y:
        failure_rotation = shear_moment_cap_undamaged * yielding_rotation / moment_curvature.mom_y
        return MomentRotation(
            mom_y=shear_moment_cap_undamaged,
            mom_c=shear_moment_cap_undamaged,
            rot_y=failure_rotation,
            rot_c=failure_rotation,
            failure=FailureType.ShearFragile
        )

    # The section reaches his ductility in moment before the shear degradation and cannot reach the shear capacity
    # No shear interaction is possible
    if (shear_rotation_undamaged >= capping_rotation)\
        and (shear_moment_cap_undamaged >= moment_curvature.mom_c):

        return MomentRotation(
            mom_y=moment_curvature.mom_y,
            mom_c=moment_curvature.mom_c,
            rot_y=yielding_rotation,
            rot_c=capping_rotation,
            failure=FailureType.Moment
        )

    shear_interaction_slope = (shear_moment_cap_residual - shear_moment_cap_undamaged)\
                               / (shear_rotation_residual - shear_rotation_undamaged)
    moment_interaction_slope = (moment_curvature.mom_c - shear_moment_cap_undamaged)\
                                / (capping_rotation - shear_rotation_undamaged)

    # No intersection in the degrading part
    # No shear interaction
    if shear_interaction_slope >= moment_interaction_slope:
        return MomentRotation(
            mom_y=moment_curvature.mom_y,
            mom_c=moment_curvature.mom_c,
            rot_y=yielding_rotation,
            rot_c=capping_rotation,
            failure=FailureType.Moment
        )

    shear_envelope_moment = (shear_moment_cap_undamaged, shear_moment_cap_undamaged, shear_moment_cap_residual)
    shear_envelope_rotation = (0, shear_rotation_undamaged, shear_rotation_residual)

    beam_curve_moment = (0, moment_curvature.mom_y, moment_curvature.mom_c)
    beam_curve_rotation = (0, yielding_rotation, capping_rotation)

    # Beam ductility overshoots the shear envelope I adjust the shear envelope
    if shear_rotation_residual <= capping_rotation:
        # extension of shear interaction definition
        shear_envelope_rotation += (capping_rotation,)
        shear_envelope_moment += (shear_moment_cap_residual,)

    intersection_point = intersection(
        beam_curve_rotation,
        beam_curve_moment,
        shear_envelope_rotation,
        shear_envelope_moment
    )

    if intersection_point is None:
        return MomentRotation(
            mom_y=moment_curvature.mom_y,
            mom_c=moment_curvature.mom_c,
            rot_y=yielding_rotation,
            rot_c=capping_rotation,
            failure=FailureType.Moment
        )

    rot_c, mom_c = intersection_point
    return MomentRotation(
        mom_y=moment_curvature.mom_y,
        mom_c=mom_c,
        rot_y=yielding_rotation,
        rot_c=rot_c,
        failure=FailureType.ShearDuctile
    )
