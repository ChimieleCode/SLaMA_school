"""
Moment-curvature of an RC section from an analytical stress block formulation.

`stress_block_moment_curvature` returns yielding and capacity moments [kNm] and curvatures [1/m] for a bending
direction and axial load [kN].

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `analytic_moment_curvature` in src/sections/basic_section.py and turned into a plain
  function implementing `MomentCurvatureStrategy` (it is stateless, so no class); the formulas are unchanged.
- The `@cache` on the function moved to the module-level cache of `rc_section`, keyed on values.
- Materials are typed with the material Protocols; docstring states the units.
"""

import numpy as np

from src.enums import Direction
from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.rc_section import RCSectionData
from src.sections.results import MomentCurvature


def stress_block_moment_curvature(
    data: RCSectionData,
    c: ConcreteModel,
    s: SteelModel,
    direction: Direction = Direction.Positive,
    axial: float = 0
) -> MomentCurvature:
    """
    Computes the moment curvature of an RC section using analytical formulation

    The yielding point has an elastic concrete in compression and the bottom steel at yielding;
    the capacity point has a rectangular stress block with the concrete at ultimate strain.

    Args:
        data: validated section data for a given section object
        c: concrete of the section
        s: steel of the rebars
        direction: direction of bending (positive mean lower reinforcement is in tension)
        axial: axial load acting on the section [kN]

    Returns:
        Moments [kNm] and curvatures [1/m] at yielding and at capacity
    """
    # Unpack data for better clarity
    E_c = c.E
    ec_u = c.epsilon_u
    fc = c.fc

    b = data.b
    h = data.h
    cop = data.cover
    As_bot = data.As
    As_top = data.As1
    d_top = cop
    d_bot = h - cop

    E_s = s.E
    ey_s = s.epsilon_y
    fy_s = s.fy

    # if direction is negative, swaps the top and bottom reinfocement
    if direction is Direction.Negative:
        As_top, As_bot = As_bot, As_top

    # Yelding point, top epsilon is positive
    ec_top = max(
        np.roots(
            [
                0.5 * E_c * b * d_bot + s.E * As_top * (1 - d_top/d_bot),
                - ey_s * E_s * As_top * (2 * d_top/d_bot - 1) - As_bot * fy_s - axial,
                - ey_s * (axial + As_bot * fy_s + E_s * As_top * ey_s * d_top/d_bot)
            ]
        )
    )

    curvature = (ec_top + ey_s) / d_bot
    n_axis_depth = d_bot * ec_top / (ec_top + ey_s)

    es_top = curvature * (n_axis_depth - cop)

    steel_stress_top = es_top * E_s
    steel_stress_bot = -fy_s

    steel_force_top = steel_stress_top * As_top
    steel_force_bot = steel_stress_bot * As_bot

    steel_moment = steel_force_top * (h/2 - d_top) + steel_force_bot * (h/2 - d_bot)
    concrete_moment = 0.5 * E_c * ec_top * b * n_axis_depth * (h/2 - n_axis_depth/3)

    moment_yielding = steel_moment + concrete_moment
    curvature_yielding = curvature

    # Capacity point, bottom epsilon is negative
    es_bot = min(
        np.roots(
            [
                -E_s * As_top * d_top/d_bot,
                axial + fy_s * As_bot + E_s * As_top * ec_u * (2 * d_top/d_bot - 1),
                (0.8 * fc * b * d_bot + E_s * As_top * ec_u * (1 - d_top/d_bot) - fy_s * As_bot - axial) * ec_u
            ]
        )
    )

    curvature = (ec_u - es_bot) / d_bot
    n_axis_depth = d_bot * ec_u / (ec_u - es_bot)
    es_top = curvature * (n_axis_depth - cop)

    # if top steel yields
    if es_top > ey_s:
        es_bot = ec_u * (0.8 * fc * b * d_bot + fy_s * (As_top - As_bot) - axial) / (fy_s * (As_top - As_bot) - axial)
        curvature = (ec_u - es_bot) / d_bot
        n_axis_depth = d_bot * ec_u / (ec_u - es_bot)
        steel_tension_top = fy_s
    else:
        steel_tension_top = es_top * E_s

    # if bottom does not yield, negative because in traction
    if abs(es_bot) < ey_s:
        print('WARNING CLASS 4 FRAGILE NOT IMPLEMENTED')
        steel_tension_bot = -fy_s
    else:
        steel_tension_bot = -fy_s

    steel_force_top = steel_tension_top * As_top
    steel_force_bot = steel_tension_bot * As_bot

    steel_moment = steel_force_top * (h/2 - d_top) + steel_force_bot * (h/2 - d_bot)
    concrete_moment = 0.8 * fc * b * n_axis_depth * (h/2 - 0.4 * n_axis_depth)

    moment_capacity = steel_moment + concrete_moment
    curvature_capacity = curvature

    return MomentCurvature(
        mom_y=moment_yielding,
        mom_c=moment_capacity,
        phi_y=curvature_yielding,
        phi_c=curvature_capacity
    )
