"""
Moment-curvature of an RC section from an analytical stress block formulation.

`stress_block_moment_curvature` returns yielding and capacity moments [kNm] and curvatures [1/m] for a bending
direction and axial load [kN].

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `analytic_moment_curvature` in src/sections/basic_section.py and turned into a plain
  function implementing `MomentCurvatureStrategy` (it is stateless, so no class); the formulas are unchanged.
- The `@cache` on the function moved to the module-level cache of `rc_section`, keyed on values.
- Materials are typed with the material Protocols; docstring states the units.

Capacity point: the neutral axis is found by equilibrium with the actual stress of each reinforcement
layer, and the capacity is the lesser curvature between concrete crushing (ec_u) and steel rupture
(steel epsilon_u), as in NZSEE 2017 Eqs. C5.7-C5.8. Yielding point: first yield, NZSEE 2017 Eq. C5.2.
"""

import numpy as np
from scipy.optimize import brentq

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

    Yielding point: first yield of the bottom steel with elastic concrete in compression (cracked
    section), NZSEE 2017 Eq. C5.2. Capacity point: lesser curvature between concrete crushing
    (stress block at ec_u) and steel rupture (steel epsilon_u), NZSEE 2017 Eqs. C5.7-C5.8.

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

    # Capacity point: the lesser curvature between concrete crushing and steel rupture
    # (NZSEE 2017, C5.5.2.1, Eqs. C5.7-C5.8), from the equilibrium of the section with the actual
    # stress of each reinforcement layer (elastic-perfectly plastic steel)
    moment_capacity, curvature_capacity = _capacity_point(
        b=b, h=h, d_top=d_top, d_bot=d_bot, As_top=As_top, As_bot=As_bot,
        fc=fc, ec_0=eps_c2(fc), ec_u=ec_u, E_s=E_s, fy_s=fy_s, es_u=s.epsilon_u, axial=axial
    )

    return MomentCurvature(
        mom_y=moment_yielding,
        mom_c=moment_capacity,
        phi_y=curvature_yielding,
        phi_c=max(curvature_capacity, curvature_yielding)
    )


# -----------------------------------------------------
# Capacity point
# -----------------------------------------------------
def _steel_stress(strain: float, E_s: float, fy_s: float) -> float:
    """Elastic-perfectly plastic steel stress [kPa] (NTC 2018, 4.1.2.1.2.2, model b without hardening)"""
    return max(-fy_s, min(fy_s, E_s * strain))


def eps_c2(fc: float) -> float:
    """
    Strain at the end of the parabolic branch of the parabola-rectangle law [-] for a concrete strength
    fc [kPa] (NTC 2018, 4.1.2.1.2.1: 0.20% for fck <= 50 MPa, 0.20% + 0.0085% (fck - 50)^0.53 above)
    """
    fck = fc * 1e-3
    return 0.002 if fck <= 50.0 else 0.002 + 0.000085 * (fck - 50.0) ** 0.53


def _parabola_rectangle(ec_top: float, x: float, b: float, h: float, fc: float, ec_0: float) -> tuple[float, float]:
    """
    Resultant [kN] and moment about mid-height [kNm] of the concrete in compression for a linear strain
    profile with top strain ``ec_top`` and neutral axis depth ``x`` (both within the section), using the
    parabola-rectangle law (NTC 2018, 4.1.2.1.2.1, Fig. 4.1.1 a, n = 2) with ec_0 = eps_c2
    """
    depth = min(x, h)
    y = np.linspace(0.0, depth, 201)
    eps = ec_top * (1.0 - y / x)
    sig = np.where(eps < ec_0, fc * (1.0 - (1.0 - eps / ec_0) ** 2), fc)
    force = float(np.trapezoid(sig, y)) * b
    moment = float(np.trapezoid(sig * (0.5 * h - y), y)) * b
    return force, moment


def _capacity_point(b: float, h: float, d_top: float, d_bot: float, As_top: float, As_bot: float,
                    fc: float, ec_0: float, ec_u: float, E_s: float, fy_s: float, es_u: float,
                    axial: float) -> tuple[float, float]:
    """
    Capacity moment [kNm] and curvature [1/m] of a rectangular section under the axial load [kN]
    (compression positive).

    Two limit states are solved independently by equilibrium on the neutral axis depth x:
    - concrete crushing: top fibre at ec_u, rectangular stress block of depth 0.8 x and stress fc
      (NTC 2018, 4.1.2.1.2.1, stress-block law, Fig. 4.1.1 d);
    - steel rupture: bottom reinforcement at -es_u, concrete with the parabola-rectangle law.
    Both strains grow with the curvature, so the capacity is the state with the lesser curvature
    (NZSEE 2017, C5.5.2.1, Eqs. C5.7-C5.8: "the lesser of" the two curvatures).
    Returns (0, 0) if no state is in equilibrium with the axial load (load beyond the section strength).
    """
    def steel_force_moment(eps_top: float, eps_bot: float) -> tuple[float, float]:
        f_top = _steel_stress(eps_top, E_s, fy_s) * As_top
        f_bot = _steel_stress(eps_bot, E_s, fy_s) * As_bot
        return f_top + f_bot, f_top * (0.5 * h - d_top) + f_bot * (0.5 * h - d_bot)

    def crushing(x: float) -> tuple[float, float, float]:
        a = min(0.8 * x, h)
        f_c = fc * b * a
        m_c = f_c * (0.5 * h - 0.5 * a)
        f_s, m_s = steel_force_moment(ec_u * (x - d_top) / x, ec_u * (x - d_bot) / x)
        return f_c + f_s, m_c + m_s, ec_u / x

    def rupture(x: float) -> tuple[float, float, float]:
        ec_top = es_u * x / (d_bot - x)
        f_c, m_c = _parabola_rectangle(ec_top, x, b, h, fc, ec_0)
        f_s, m_s = steel_force_moment(es_u * (x - d_top) / (d_bot - x), -es_u)
        return f_c + f_s, m_c + m_s, (ec_top + es_u) / d_bot

    candidates = []
    x_lo, x_hi = 1e-6 * d_bot, 50.0 * h
    if (crushing(x_lo)[0] - axial) * (crushing(x_hi)[0] - axial) < 0:
        x = brentq(lambda x: crushing(x)[0] - axial, x_lo, x_hi, xtol=1e-9)
        candidates.append(crushing(x)[1:])
    # steel rupture can govern only while the top concrete strain is below ec_u
    x_max = d_bot * ec_u / (ec_u + es_u)
    if (rupture(x_lo)[0] - axial) * (rupture(x_max)[0] - axial) < 0:
        x = brentq(lambda x: rupture(x)[0] - axial, x_lo, x_max, xtol=1e-9)
        candidates.append(rupture(x)[1:])
    if not candidates:
        return 0.0, 0.0
    moment, curvature = min(candidates, key=lambda mc: mc[1])
    return moment, curvature


def _confined_capacity_point(b: float, h: float, d_top: float, d_bot: float, As_top: float, As_bot: float,
                             core, E_s: float, fy_s: float, es_u: float, axial: float,
                             n_steps: int = 60) -> tuple[float, float]:
    """
    Peak moment [kNm] and capacity curvature [1/m] of a section whose cover has spalled, with the
    confined core (``core``: `ConfinedCore`) following the stress-strain law of Mander et al. (1988).

    The moment-curvature is traced by increasing the strain of the top core fibre up to core.eps_cu,
    solving the equilibrium on the neutral axis depth at every step. The capacity curvature is the first
    of (NZSEE 2017, C5.5.2.1, note to Table C5.6): (i) a drop of the moment below 80% of the peak,
    (ii) the confined-concrete strain limit core.eps_cu, (iii) the steel strain limit es_u (bottom
    steel). Moments about the mid-height of the gross section. Returns (0, 0) if no step is in
    equilibrium with the axial load.
    """
    from src.sections.models.confinement import mander_stress

    top, h_c, b_c = core.offset, core.h_c, core.b_c
    dt, dbot = d_top - top, d_bot - top          # steel depths from the top of the core

    def state(eps_top: float, x: float) -> tuple[float, float]:
        depth = min(x, h_c)
        y = np.linspace(0.0, depth, 121)
        sig = np.array([mander_stress(eps_top * (1.0 - yi / x), core) for yi in y])
        f_c = float(np.trapezoid(sig, y)) * b_c
        m_c = float(np.trapezoid(sig * (0.5 * h - top - y), y)) * b_c
        f_top = _steel_stress(eps_top * (x - dt) / x, E_s, fy_s) * As_top
        f_bot = _steel_stress(eps_top * (x - dbot) / x, E_s, fy_s) * As_bot
        return f_c + f_top + f_bot, m_c + f_top * (0.5 * h - d_top) + f_bot * (0.5 * h - d_bot)

    m_peak, phi_cap, last = 0.0, 0.0, None
    for eps_top in np.linspace(core.eps_cu / n_steps, core.eps_cu, n_steps):
        f = lambda x: state(eps_top, x)[0] - axial   # noqa: E731
        x_lo, x_hi = 1e-6 * dbot, 50.0 * h
        if f(x_lo) * f(x_hi) >= 0:
            if last is None:
                continue                             # strain still too small to carry the axial load
            break                                    # the axial load exceeds the capacity at this strain
        x = brentq(f, x_lo, x_hi, xtol=1e-9)
        m, phi = state(eps_top, x)[1], eps_top / x
        eps_steel = eps_top * (x - dbot) / x
        if eps_steel <= -es_u:                       # (iii) steel strain limit: interpolate to it
            if last is not None:
                e0, p0 = last
                phi = p0 + (phi - p0) * (-es_u - e0) / (eps_steel - e0)
            m_peak, phi_cap = max(m_peak, m), phi
            break
        if m < 0.8 * m_peak:                         # (i) strength drop
            break
        m_peak, phi_cap, last = max(m_peak, m), phi, (eps_steel, phi)
    return m_peak, phi_cap
