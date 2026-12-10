"""
Shear capacity of an RC section after NZSEE 2017.

`nzsee2017_shear` returns the undamaged and residual shear capacities [kN] (concrete, stirrup and axial
contributions reduced by 0.85, NZSEE 2017 Eq. C5.24) and the curvature ductilities bounding the
degradation of the concrete contribution.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `shear_NZSEE2017` in src/sections/basic_section.py and turned into a plain function
  implementing `ShearStrategy` (it is stateless, so no class); the formulas are unchanged.
- The `@cache` on the function moved to the module-level cache of `rc_section`, keyed on values.
- The NTC2018 placeholder (`NotImplemented` in the old config dict) is gone: only implemented
  strategies are provided.

Implementation notes (NZSEE 2017, Section C5, C5.5.2.3, Eqs. C5.24-C5.35):
- alpha uses M / (V D) = Lv / h, with the shear span Lv = L / 2 of a member in double bending
  (Eq. C5.25).
- The concrete contribution uses 0.8 Ag, with Ag = b h for columns and Ag = bw d for beams (Eq. C5.25).
- The stirrup contribution is Av fyt d / s for beams (Eq. C5.26) and Av fyt D'' cot(30 deg) / s for
  columns (Eq. C5.27), D'' being the depth of the core, taken as h - 2 cover.
- The degradation of the concrete contribution is gamma 0.29 -> 0.05 between curvature ductility 3
  and 15 for beams and columns (Kowalsky & Priestley 2000, UCSD model; NZSEE 2017 Fig. C5.12a, a single
  panel "beams and columns"; Del Vecchio et al. 2017, Fig. 23). The separate beam curve 0.20 -> 0.05
  between 3 and 7 of Priestley et al. (2007) and of the NZSEE 2016 draft (Fig. C5.9), used by
  Del Vecchio et al. (2017, Fig. 20), is not adopted.
- Only a compressive axial load contributes (Eq. C5.35, "N = axial compressive load"); a tensile
  load gives no contribution.
"""
import math

from src.enums import SectionType
from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.rc_section import RCSectionData
from src.sections.results import ShearEnvelope

# Degradation of the concrete contribution: (gamma undamaged, gamma residual) [MPa^0.5] and the
# curvature ductilities where the degradation starts and ends
GAMMA_COLUMNS = ((0.29, 0.05), (3, 15))    # Kowalsky & Priestley (2000); NZSEE 2017 Fig. C5.12a
GAMMA_BEAMS = GAMMA_COLUMNS                # NZSEE 2017 Fig. C5.12a: one curve for beams and columns

# Depth of the compression zone in the arch-action term, as a fraction of the section height
# (the "indicative neutral axis" of the original implementation)
NEUTRAL_AXIS_RATIO = 0.15


def nzsee2017_shear(
    data: RCSectionData,
    c: ConcreteModel,
    s: SteelModel,
    L: float,
    axial: float = 0.0,
    section_type: SectionType = SectionType.Column
) -> ShearEnvelope:
    """
    Probable shear capacity of NZSEE 2017 (Section C5, Eqs. C5.24-C5.35), modified UCSD model
    (Kowalsky & Priestley 2000):

        V = 0.85 (Vc + Vs + Vn)                                         (C5.24)
        Vc = alpha beta gamma sqrt(fc) 0.8 Ag                           (C5.25)
            alpha = 3 - M/(V D), 1 <= alpha <= 1.5, M/V = Lv = L/2 (double bending), D = h
            beta = 0.5 + 20 rho_l <= 1, rho_l = total longitudinal ratio
            Ag = b h (columns), bw d (beams)
        Vs = Av fyt d / s (beams, 45 deg)                               (C5.26)
        Vs = Av fyt D'' cot(30 deg) / s (columns, D'' = h - 2 cover)    (C5.27)
        Vn = N (D - c) / L, N compressive (reverse bending)             (C5.35)

    Args:
        data: validated section data for a given section object
        c: concrete of the section
        s: steel of the rebars (also used for the stirrups)
        L: clear length of the element that contains the section [m]
        axial: axial load acting on the section [kN], compression positive
        section_type: beam or column

    Returns:
        Undamaged and residual shear capacities [kN] with the curvature ductilities where the
        degradation of the concrete contribution starts and ends
    """
    fc_MPa = c.fc * 1e-3
    b, h = data.b, data.h
    d = h - data.cover
    is_beam = section_type is SectionType.Beam
    (gamma_0, gamma_1), (duc_0, duc_1) = GAMMA_BEAMS if is_beam else GAMMA_COLUMNS

    # concrete contribution (C5.25)
    alpha = min(1.5, max(1.0, 3.0 - 0.5 * L / h))
    beta = min(1.0, 0.5 + 20.0 * (data.As + data.As1) / (b * h))
    area = b * d if is_beam else b * h
    shear_concrete = [alpha * beta * g * math.sqrt(fc_MPa) * 1e3 * 0.8 * area for g in (gamma_0, gamma_1)]

    # stirrup contribution (C5.26 beams, C5.27 columns)
    if data.s <= 0:
        shear_steel = 0.0
    elif is_beam:
        shear_steel = data.Ast * s.fy * d / data.s
    else:
        core_depth = h - 2.0 * data.cover
        shear_steel = data.Ast * s.fy * core_depth / data.s / math.tan(math.radians(30.0))

    # axial load contribution (C5.35), compression only
    shear_axial = 0.0 if is_beam else max(axial, 0.0) * (h - NEUTRAL_AXIS_RATIO * h) / L

    undamaged, residual = (0.85 * (vc + shear_steel + shear_axial) for vc in shear_concrete)
    return ShearEnvelope(
        cap_undamaged=undamaged,
        cap_residual=residual,
        duc_undamaged=duc_0,
        duc_residual=duc_1
    )
