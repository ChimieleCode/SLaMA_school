"""
Confinement of the concrete core of a rectangular section by closed stirrups.

`confinement_effective` applies the detailing rules of NZSEE 2017 (C5.5.2.1, p. C5-63) that tell when
the stirrups confine the core; `confined_core` returns the core geometry and the confined concrete
of Mander, Priestley & Park (1988) with the ultimate strain of NZSEE 2017 Table C5.6; `mander_stress`
is the stress-strain law of the confined concrete.
"""
import math
from dataclasses import dataclass

from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.models.stress_block import eps_c2
from src.sections.rc_section import RCSectionData

# NZSEE 2017 Table C5.6: limit of the ultimate strain of the confined concrete "in ordinary situations"
EPS_CU_CONFINED_MAX = 0.015


@dataclass(frozen=True)
class ConfinedCore:
    """
    Confined core of a rectangular section

    Attributes:
        b_c, h_c: core width and depth, to the centreline of the perimeter hoop [m]
        offset: distance from the section face to the core edge [m]
        fcc: confined compressive strength [kPa]
        eps_cc: strain at the confined strength [-]
        eps_cu: ultimate strain of the confined concrete [-]
        E: elastic modulus of the concrete [kPa]
    """
    b_c: float
    h_c: float
    offset: float
    fcc: float
    eps_cc: float
    eps_cu: float
    E: float


def confinement_effective(data: RCSectionData) -> tuple[bool, str]:
    """
    Detailing check of NZSEE 2017 (C5.5.2.1, p. C5-63) for the confinement of the core

    Unconfined if at least one applies: hoop ends with 90 degree hooks, or stirrup spacing in the
    potential plastic hinge s >= d/2 or s >= 16 db. A confined core "may be assumed" with s < d/2 and
    s < 12 db. Between 12 db and 16 db the guideline gives no rule: the core is taken as unconfined
    (conservative). The condition "only corner bars restrained" cannot be checked from the input.

    Args:
        data: section data (eq_bar_diameter in m, stirrup_hook_angle in degrees or None)

    Returns:
        (True, reason) if the stirrups confine the core, (False, reason) otherwise
    """
    if data.Ast <= 0.0 or data.s <= 0.0:
        return False, 'no stirrups'
    if data.stirrup_hook_angle is not None and data.stirrup_hook_angle <= 90.0:
        return False, f'stirrup hooks at {data.stirrup_hook_angle:g} degrees'
    d = data.h - data.cover
    if data.s >= 0.5 * d:
        return False, f's = {data.s:g} m >= d/2'
    if data.s >= 12.0 * data.eq_bar_diameter:
        return False, f's = {data.s:g} m >= 12 db'
    return True, 's < d/2 and s < 12 db'


def confined_core(data: RCSectionData, c: ConcreteModel, s: SteelModel) -> ConfinedCore:
    """
    Confined concrete of the core (Mander, Priestley & Park 1988) for a rectangular hoop with two legs
    in each direction (input ``Ast`` = area of the legs in one direction)

    - core to the hoop centreline, taken at the outer face of the longitudinal bars: offset = cover - db/2
    - confinement effectiveness ke (Mander et al. 1988, Eq. 10), with the clear distances between the
      restrained corner bars and the clear hoop spacing s' = s - db
    - lateral pressure fl = ke rho fyh in each direction; the average of the two directions enters the
      equal-confinement strength (Mander et al. 1988, Eq. 29); eps_cc = eps_co [1 + 5 (fcc/fc - 1)], eps_co = 0.002
    - ultimate strain eps_cu = 0.004 + 1.4 rho_s fyh eps_su / fcc <= 0.015 (NZSEE 2017 Table C5.6,
      after Priestley, Seible & Calvi 1996), rho_s = rho_x + rho_y, stirrups of the same steel

    Args:
        data: section data (m, m2)
        c: unconfined concrete
        s: steel of the stirrups

    Returns:
        Core geometry and confined concrete parameters
    """
    db = data.eq_bar_diameter
    offset = max(data.cover - 0.5 * db, 0.0)
    b_c = data.b - 2.0 * offset
    h_c = data.h - 2.0 * offset
    rho_x = data.Ast / (data.s * h_c)
    rho_y = data.Ast / (data.s * b_c)
    rho_cc = (data.As + data.As1) / (b_c * h_c)
    w_x, w_y = max(b_c - db, 0.0), max(h_c - db, 0.0)
    s_clear = max(data.s - db, 0.0)
    ke = ((1.0 - (2.0 * w_x ** 2 + 2.0 * w_y ** 2) / (6.0 * b_c * h_c))
          * (1.0 - s_clear / (2.0 * b_c)) * (1.0 - s_clear / (2.0 * h_c)) / (1.0 - rho_cc))
    ke = min(max(ke, 0.0), 1.0)
    fl = 0.5 * ke * (rho_x + rho_y) * s.fy
    ratio = fl / c.fc
    fcc = max(c.fc * (-1.254 + 2.254 * math.sqrt(1.0 + 7.94 * ratio) - 2.0 * ratio), c.fc)
    # eps_co of the unconfined concrete: 0.002 (Mander et al. 1988, after Eq. 5: "0.002 can be assumed";
    # eps_c2 of NTC 2018 4.1.2.1.2.1)
    eps_cc = eps_c2(c.fc) * (1.0 + 5.0 * (fcc / c.fc - 1.0))
    eps_cu = 0.004 + 1.4 * (rho_x + rho_y) * s.fy * s.epsilon_u / fcc
    eps_cu = max(min(eps_cu, EPS_CU_CONFINED_MAX), c.epsilon_u)
    return ConfinedCore(b_c=b_c, h_c=h_c, offset=offset, fcc=fcc, eps_cc=eps_cc, eps_cu=eps_cu, E=c.E)


def mander_stress(eps: float, core: ConfinedCore) -> float:
    """
    Stress [kPa] of the confined concrete at the compressive strain ``eps`` (Mander et al. 1988,
    Eqs. 3-6): f = fcc x r / (r - 1 + x^r), x = eps / eps_cc, r = E / (E - fcc / eps_cc)
    """
    if eps <= 0.0:
        return 0.0
    e_sec = core.fcc / core.eps_cc
    r = core.E / (core.E - e_sec) if core.E > e_sec else 50.0
    x = eps / core.eps_cc
    return core.fcc * x * r / (r - 1.0 + x ** r)
