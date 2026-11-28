"""
Plastic hinge length of an RC section after Priestley.

`priestley_plastic_hinge` returns the plastic hinge length [m] as a term proportional to the shear length
(capped by the steel fu/fy ratio) plus the strain penetration of the longitudinal bars.

Changes from Michele's original implementation (commit 1a29efe):
- New module: extracted from `BasicSection._plastic_hinge_length_cached` (a cached static method) into a
  plain function implementing `PlasticHingeStrategy` (it is stateless, so no class); the formula is unchanged.
- Caching moved to the module-level cache of `rc_section`, keyed on values.
"""

from src.materials.protocols import SteelModel
from src.sections.rc_section import RCSectionData


def priestley_plastic_hinge(
    data: RCSectionData,
    s: SteelModel,
    L: float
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
