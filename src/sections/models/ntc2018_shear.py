"""
Cyclic shear capacity of NTC 2018 Circolare 2019, C8.7.2.3.5.

`ntc2018_shear` returns the envelope of the shear capacity [kN] as a function of the chord-rotation
ductility mu = theta / theta_y:

    VR(mu_pl) = 1/gamma_el [ (h - x) / (2 Lv) min(N; 0.55 Ac fc)
                + (1 - 0.05 min(5; mu_pl)) (0.16 max(0.5; 100 rho_tot) (1 - 0.16 min(5; Lv/h)) sqrt(fc) Ac + Vw) ]
                                                                         (Eq. C8.7.2.8, MN and m)
    mu_pl = mu - 1, Vw = rho_sx bw z fyw (Eq. C8.7.2.9), z = 0.9 d, x = h (0.25 + 0.85 N / (Ac fc))

- mu <= 2: the larger between VR and the non-seismic truss resistance (NTC 2018 Eq. 4.1.29);
- mu >= 3: VR; linear interpolation between mu = 2 and 3; VR is constant beyond mu_pl = 5 (mu = 6);
- every value is limited by the "shear-compression" resistance of NTC 2018 Eq. 4.1.28 with theta = 45 deg.

Mean strengths, no partial or confidence factors, gamma_el = 1 (mean capacity). Ac = b d, Lv = L / 2,
N compressive (zero if tensile), stirrups of the longitudinal steel.
"""
import math

from src.enums import SectionType
from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.rc_section import RCSectionData
from src.sections.results import ShearEnvelope

GAMMA_EL = 1.0    # Circolare C8.7.2.3.5: 1.15 for primary members; 1.0 for a mean-capacity assessment
NU = 0.5          # NTC 2018 4.1.2.3.5.2: reduced strength of the web concrete nu fcd


def _alpha_c(sigma_cp: float, fc: float) -> float:
    """NTC 2018 4.1.2.3.5.2: increase factor of the web-concrete resistance for the mean axial stress"""
    r = sigma_cp / fc
    if r <= 0.0:
        return 1.0
    if r < 0.25:
        return 1.0 + r
    if r <= 0.5:
        return 1.25
    return max(2.5 * (1.0 - r), 0.0)


def _truss(d: float, b: float, Asw: float, s: float, fyw: float, fc: float, alpha_c: float) -> tuple[float, float]:
    """
    Non-seismic truss resistance [kN] (NTC 2018 Eqs. 4.1.27-4.1.29, vertical stirrups): the strut angle
    with 1 <= cot(theta) <= 2.5 that maximises min(VRsd, VRcd); also returns VRcd at theta = 45 deg
    """
    def vrsd(ct: float) -> float:
        return 0.9 * d * Asw / s * fyw * ct if s > 0 else 0.0

    def vrcd(ct: float) -> float:
        return 0.9 * d * b * alpha_c * NU * fc * ct / (1.0 + ct ** 2)

    if vrsd(2.5) <= vrcd(2.5):
        ct = 2.5
    elif vrsd(1.0) >= vrcd(1.0):
        ct = 1.0
    else:   # VRsd = VRcd: Asw fyw / s = b alpha_c nu fc / (1 + ct^2)
        ct = math.sqrt(max(b * alpha_c * NU * fc * s / (Asw * fyw) - 1.0, 1.0))
    return min(vrsd(ct), vrcd(ct)), vrcd(1.0)


def ntc2018_shear(
    data: RCSectionData,
    c: ConcreteModel,
    s: SteelModel,
    L: float,
    axial: float = 0.0,
    section_type: SectionType = SectionType.Column
) -> ShearEnvelope:
    """
    Shear envelope of NTC 2018 Circolare 2019 C8.7.2.3.5, in rotation ductility (see the module docstring)

    Args:
        data: section data (m, m2)
        c: concrete (kPa)
        s: steel of the longitudinal bars and stirrups (kPa)
        L: clear length of the element [m]
        axial: axial load [kN], compression positive
        section_type: beam or column (same expression)

    Returns:
        Shear capacities [kN] at mu = 2 (undamaged), 3 (intermediate point) and 6 (residual)
    """
    b, h = data.b, data.h
    d = h - data.cover
    ac = b * d
    lv = 0.5 * L
    fc_MPa = c.fc * 1e-3
    n = max(axial, 0.0)
    x = h * min(0.25 + 0.85 * n / (ac * c.fc), 1.0)
    rho_tot = (data.As + data.As1) / ac
    vw = data.Ast / data.s * 0.9 * d * s.fy if data.s > 0 else 0.0      # rho_sx bw z fyw [kN]

    def vr(mu_pl: float) -> float:
        n_term = (h - x) / (2.0 * lv) * min(n, 0.55 * ac * c.fc)
        vc = (0.16 * max(0.5, 100.0 * rho_tot) * (1.0 - 0.16 * min(5.0, lv / h))
              * math.sqrt(fc_MPa) * 1e3 * ac)
        return (n_term + (1.0 - 0.05 * min(5.0, mu_pl)) * (vc + vw)) / GAMMA_EL

    v_truss, v_crush = _truss(d, b, data.Ast, data.s, s.fy, c.fc, _alpha_c(n / ac, c.fc))
    v2 = min(max(v_truss, vr(1.0)), v_crush)
    v3 = min(vr(2.0), v_crush)
    v6 = min(vr(5.0), v_crush)
    return ShearEnvelope(cap_undamaged=v2, cap_residual=v6, duc_undamaged=2.0, duc_residual=6.0,
                         points=((3.0, v3),), ductility='rotation')
