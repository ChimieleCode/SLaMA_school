"""
M-N domain of an RC section from four characteristic points.

`four_points_mn_domain` returns the points A (pure tension), B, C and D (pure compression) with moments in
kNm and axial loads in kN (negative in tension), using a rectangular concrete stress block.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `four_points_MN_domain` in src/sections/basic_section.py and turned into a plain function
  implementing `MNDomainStrategy` (it is stateless, so no class); the formulas are unchanged.
- The `@cache` on the function moved to the module-level cache of `rc_section`, keyed on values.
- Materials are typed with the material Protocols; docstring states the units.

The stress of the top reinforcement at points B and C is limited to +/-fy, also when it is in tension
(elastic-perfectly plastic steel, NTC 2018 4.1.2.1.2.2).
"""

from src.enums import Direction
from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.rc_section import RCSectionData
from src.sections.results import MNDomain


def four_points_mn_domain(
    data: RCSectionData,
    c: ConcreteModel,
    s: SteelModel,
    direction: Direction = Direction.Positive
) -> MNDomain:
    """
    Computes the four points of the domain

    A: pure tension, B: balanced point with concrete at ultimate strain and the bottom steel at 1%
    strain, C: concrete at ultimate strain and bottom steel at yielding, D: pure compression.
    The concrete uses a rectangular stress block (fc over 0.8 of the neutral axis depth).

    Args:
        data: validated section data for a given section object
        c: concrete of the section
        s: steel of the rebars
        direction: direction of bending (positive mean lower reinforcement is in tension)

    Returns:
        Points A, B, C, D in order, moments in kNm and axial loads in kN (negative in tension)
    """
    # Unpack data for better clarity
    ec_u = c.epsilon_u
    fc = c.fc

    b = data.b
    h = data.h
    cop = data.cover
    As_bot = data.As
    As_top = data.As1

    E_s = s.E
    ey_s = s.epsilon_y
    fy_s = s.fy

    # if direction is negative, swaps the top and bottom reinfocement
    if direction is Direction.Negative:
        As_top, As_bot = As_bot, As_top

    # Point A
    axial_A = - fy_s * (As_top + As_bot)
    moment_A = fy_s * (As_bot - As_top) * (h / 2 - cop)

    # Point B
    neutral_axis = (h - cop) * ec_u / (ec_u + 10**-2)
    es_top = ec_u/neutral_axis * (neutral_axis - cop)

    axial_B = (
        neutral_axis * 0.8 * b * fc
        + As_top * max(-fy_s, min(E_s * es_top, fy_s))
        - As_bot * fy_s
        )
    moment_B = (
        neutral_axis * 0.8 * b * fc * (h/2 - 0.4 * neutral_axis)
        + As_top * max(-fy_s, min(E_s * es_top, fy_s)) * (h/2 - cop)
        + As_bot * fy_s * (h/2 - cop)
    )

    # Point C
    neutral_axis = (h - cop) * ec_u / (ec_u + ey_s)
    es_top = ec_u/neutral_axis * (neutral_axis - cop)

    axial_C = (
        neutral_axis * 0.8 * b * fc
        + As_top * max(-fy_s, min(E_s * es_top, fy_s))
        - As_bot * fy_s
        )
    moment_C = (
        neutral_axis * 0.8 * b * fc * (h/2 - 0.4 * neutral_axis)
        + As_top * max(-fy_s, min(E_s * es_top, fy_s)) * (h/2 - cop)
        + As_bot * fy_s * (h/2 - cop)
    )

    # Point D
    axial_D = b * h * fc - axial_A
    moment_D = - moment_A

    return MNDomain(
        moment= [
            moment_A,
            moment_B,
            moment_C,
            moment_D
        ],
        axial = [
            axial_A,
            axial_B,
            axial_C,
            axial_D
        ]
    )
