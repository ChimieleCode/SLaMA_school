"""
Shear capacity of an RC section after NZSEE 2017.

`nzsee2017_shear` returns the undamaged and residual shear capacities [kN] (concrete, stirrup and axial
contributions reduced by 0.85) and the fixed ductilities (3 and 15) bounding the degradation.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `shear_NZSEE2017` in src/sections/basic_section.py and turned into a plain function
  implementing `ShearStrategy` (it is stateless, so no class); the formulas are unchanged.
- The `@cache` on the function moved to the module-level cache of `rc_section`, keyed on values.
- The NTC2018 placeholder (`NotImplemented` in the old config dict) is gone: only implemented
  strategies are provided.
"""
import math

import numpy as np

from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.rc_section import RCSectionData
from src.sections.results import ShearEnvelope


def nzsee2017_shear(
    data: RCSectionData,
    c: ConcreteModel,
    s: SteelModel,
    L: float,
    axial: float = 0.0
) -> ShearEnvelope:
    """
    Shear capacity model provided by NZSEE2017

    Concrete, stirrup and axial contributions summed and reduced by 0.85; the concrete
    contribution is evaluated with two coefficients (0.29, 0.05) for the undamaged and residual states.

    Args:
        data: validated section data for a given section object
        c: concrete of the section
        s: steel of the rebars
        L: length of the element that contains the section [m]
        axial: axial load acting on the section [kN]

    Returns:
        Undamaged and residual shear capacities [kN] with the fixed ductilities (3 and 15)
        where degradation starts and ends
    """
    # Unpack data for better clarity
    fc = c.fc

    b = data.b
    h = data.h
    s_spacing = data.s          # stirups spacing
    cop = data.cover
    As_bot = data.As
    As_top = data.As1
    d_top = cop
    d_bot = h - cop

    fy_s = s.fy

    section_depth = d_bot - d_top

    # concrete contribution
    alpha = min(
        1.5,
        max(
            1,
            3 - L/h
        )
    )
    beta = min(
        1,
        0.5 + 20 * (As_top + As_bot) / (b * h)
    )
    gamma = np.array([0.29, 0.05])

    shear_concrete = gamma * alpha * beta * 0.8 * section_depth * b * math.sqrt(fc * 10**-3) * 10**3

    # steel contribution
    shear_steel = data.Ast * fy_s * section_depth/s_spacing

    # axial contribution
    indicative_neutral_axis = 0.15 * h
    shear_axial = axial * (h - indicative_neutral_axis) / L

    # total shear capacity
    shear_capacity = (shear_concrete + shear_axial + shear_steel) * 0.85

    return ShearEnvelope(
        cap_undamaged=shear_capacity[0],
        cap_residual=shear_capacity[1],
        duc_undamaged=3,
        duc_residual=15
    )
