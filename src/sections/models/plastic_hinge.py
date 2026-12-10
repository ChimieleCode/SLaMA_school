"""
Plastic hinge length of an RC section after Priestley.

`priestley_plastic_hinge` returns the plastic hinge length [m] as a term proportional to the shear length
(capped by the steel fu/fy ratio) plus the strain penetration of the longitudinal bars.

Changes from Michele's original implementation (commit 1a29efe):
- New module: extracted from `BasicSection._plastic_hinge_length_cached` (a cached static method) into a
  plain function implementing `PlasticHingeStrategy` (it is stateless, so no class); the formula is unchanged.
- Caching moved to the module-level cache of `rc_section`, keyed on values.
"""

import math

from dataclasses import dataclass

from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.rc_section import RCSectionData


def priestley_plastic_hinge(
    data: RCSectionData,
    s: SteelModel,
    L: float,
    c: ConcreteModel | None = None
) -> float:
    """
    Plastic hinge length: strain penetration plus a term proportional to the shear length

    Args:
        data: validated section data (equivalent bar diameter in mm)
        s: steel of the rebars
        L: length of the element that contains the section [m]

    Returns:
        Plastic hinge length [m]
    """
    k_factor = min(
        0.08,
        0.2 * (s.fu / s.fy - 1)
    )
    strain_penetration = 0.022 * s.fy * data.eq_bar_diameter * 10**-3
    return k_factor * L / 2 + strain_penetration


def ntc2018_plastic_hinge(
    data: RCSectionData,
    s: SteelModel,
    L: float,
    c: ConcreteModel | None = None
) -> float:
    """
    Plastic hinge length of NTC 2018 Circolare 2019 (Eq. C8.7.2.6, from EC8-3 A.9), returned already
    multiplied by the factor (1 - 0.5 Lpl / Lv) of Eq. C8.7.2.5, so that theta_u - theta_y =
    (phi_u - phi_y) * length (gamma_el = 1, mean capacity):

        Lpl = 0.1 Lv + 0.17 h + 0.24 db fy / sqrt(fc)   (fy, fc in MPa; lengths in m), Lv = L / 2

    Args:
        data: section data (eq_bar_diameter in m)
        s: steel of the longitudinal bars
        L: clear length of the element [m]
        c: concrete of the section

    Returns:
        Effective plastic hinge length [m]
    """
    assert c is not None, 'the NTC 2018 plastic hinge needs the concrete strength'
    fc = c.fc
    lv = 0.5 * L
    lpl = 0.1 * lv + 0.17 * data.h + 0.24 * data.eq_bar_diameter * (s.fy * 1e-3) / math.sqrt(fc * 1e-3)
    return lpl * (1.0 - 0.5 * lpl / lv) if lv > 0 else lpl


@dataclass(frozen=True)
class ReducedPlasticHinge:
    """
    Plastic hinge length of a base strategy times a reduction factor. NZSEE 2017 (C5.5.2.2, p. C5-68)
    recommends Lp / 5 with plain round bars, a low longitudinal reinforcement ratio (rho_l < sqrt(fc) /
    (4 fy)) or an inadequately constructed cold joint, where the plasticity concentrates in one crack.

    Attributes:
        base: plastic hinge strategy being reduced
        factor: reduction factor (0.2 in NZSEE 2017)
    """
    base: object
    factor: float = 0.2

    def __call__(self, data: RCSectionData, s: SteelModel, L: float, c: ConcreteModel | None = None) -> float:
        return self.factor * self.base(data, s, L, c)
