"""
Shear capacity of ASCE/SEI 41-13, as a function of the displacement (chord-rotation)
ductility mu.

Columns, ASCE 41-13 Eq. 10-3 (MPa units, Sezen & Moehle 2004):

    Vn = k [ Av fy d / s + lambda 0.5 sqrt(fc) / (M / V d) sqrt(1 + Nu / (0.5 sqrt(fc) Ag)) 0.8 Ag ]

    k = 1 for mu <= 2, 0.7 for mu >= 6, linear in between; 2 <= M / (V d) <= 4 with M / V = Lv = L / 2;
    d = 0.8 h (permitted by Eq. 10-3); Nu compressive (zero if tensile); lambda = 1 (normal-weight).

Beams, ASCE 41-13 10.3.4: strength according to ACI 318, Vn = Vc + Vs with Vc = 0.17 lambda sqrt(fc) bw d
(ACI 318-14 22.5.5.1; 2 lambda sqrt(fc) bw d in psi units) and Vs = Av fy d / s. In yielding regions with
moderate or high ductility demand (mu >= 2, ASCE 41-13 Table 10-6) the provisions for ductile members
apply (ACI 318-14 18.6.5.2): Vc = 0 when the earthquake-induced shear is at least half of the design
shear and the axial load is below Ag fc / 20, which holds for beams in a lateral push.

Both: transverse reinforcement no more than 50% effective when s > d / 2 and ineffective when s > d
(ASCE 41-13 10.3.4). Mean strengths, no strength reduction factor.
"""
import math

from src.enums import SectionType
from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.rc_section import RCSectionData
from src.sections.results import ShearEnvelope


def _stirrup_effectiveness(s: float, d: float) -> float:
    """ASCE 41-13 10.3.4: 1 for s <= d/2, 0.5 for d/2 < s <= d, 0 for s > d"""
    if s <= 0 or s > d:
        return 0.0
    return 0.5 if s > 0.5 * d else 1.0


def asce41_shear(
    data: RCSectionData,
    c: ConcreteModel,
    s: SteelModel,
    L: float,
    axial: float = 0.0,
    section_type: SectionType = SectionType.Column
) -> ShearEnvelope:
    """
    Shear envelope of ASCE 41-13 in rotation ductility (see the module docstring)

    Args:
        data: section data (m, m2)
        c: concrete (kPa)
        s: steel of the longitudinal bars and stirrups (kPa)
        L: clear length of the element [m]
        axial: axial load [kN], compression positive
        section_type: beam (ACI 318) or column (Eq. 10-3)

    Returns:
        Shear capacities [kN] at the ductilities where the degradation starts and ends
    """
    sqrt_fc = math.sqrt(c.fc * 1e-3) * 1e3        # sqrt(MPa) expressed in kPa
    b, h = data.b, data.h
    if section_type is SectionType.Beam:
        d = h - data.cover
        vs = data.Ast * s.fy * d / data.s * _stirrup_effectiveness(data.s, d) if data.s > 0 else 0.0
        vc = 0.17 * sqrt_fc * b * d
        # low ductility (mu < 2): Vc + Vs; moderate or high (mu >= 2): Vs only
        return ShearEnvelope(cap_undamaged=vc + vs, cap_residual=vs, duc_undamaged=2.0, duc_residual=2.01,
                             ductility='rotation')
    d = 0.8 * h
    ag = b * h
    m_vd = min(max(0.5 * L / d, 2.0), 4.0)
    nu = max(axial, 0.0)
    vc = 0.5 * sqrt_fc / m_vd * math.sqrt(1.0 + nu / (0.5 * sqrt_fc * ag)) * 0.8 * ag
    vs = data.Ast * s.fy * d / data.s * _stirrup_effectiveness(data.s, d) if data.s > 0 else 0.0
    v1 = vc + vs
    return ShearEnvelope(cap_undamaged=v1, cap_residual=0.7 * v1, duc_undamaged=2.0, duc_residual=6.0,
                         ductility='rotation')
