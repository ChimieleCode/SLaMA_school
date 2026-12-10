"""
Configurable moment-curvature and M-N domain strategies.

`RCMomentCurvature` extends the stress-block moment-curvature with the user options:
- confinement of the core: 'unconfined' (default, the original model), 'confined' (Mander et al. 1988
  core whenever there are stirrups) or 'auto' (confined only where NZSEE 2017 p. C5-63 allows it);
- yield curvature: 'first_yield' (default, NZSEE 2017 Eq. C5.2, the original model) or 'nzsee'
  (equivalent yield curvature 2.0 ey / h of rectangular sections, NZSEE 2017 Eq. C5.3, with the yield
  moment equal to the probable moment, bilinear of NZSEE 2017 Fig. C5.7).
With the default options it returns exactly `stress_block_moment_curvature`.

`AnalyticMNDomain` builds the M-N domain from the same capacity point (lesser curvature between
concrete crushing and steel rupture, with the same confinement option) at 41 axial loads between pure
tension and pure compression, instead of the four points of `four_points_mn_domain`.
"""
from dataclasses import dataclass

import numpy as np

from src.enums import Direction
from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.models.confinement import confined_core, confinement_effective
from src.sections.models.stress_block import (
    _capacity_point,
    _confined_capacity_point,
    stress_block_moment_curvature,
)
from src.sections.rc_section import RCSectionData
from src.sections.results import MNDomain, MomentCurvature

CONFINEMENT_OPTIONS = ('unconfined', 'confined', 'auto')
YIELD_CURVATURE_OPTIONS = ('first_yield', 'nzsee')


def _core(data: RCSectionData, c: ConcreteModel, s: SteelModel, confinement: str):
    """Confined core if the confinement option applies to the section, None otherwise"""
    if confinement == 'unconfined' or data.Ast <= 0.0 or data.s <= 0.0:
        return None
    if confinement == 'auto' and not confinement_effective(data)[0]:
        return None
    return confined_core(data, c, s)


def _layers(data: RCSectionData, direction: Direction) -> tuple[float, float]:
    """Top and bottom reinforcement areas for the bending direction (positive: bottom in tension)"""
    if direction is Direction.Negative:
        return data.As, data.As1
    return data.As1, data.As


@dataclass(frozen=True)
class RCMomentCurvature:
    """
    Moment-curvature strategy with the confinement and yield-curvature options

    Attributes:
        confinement: 'unconfined', 'confined' or 'auto'
        yield_curvature: 'first_yield' or 'nzsee'
    """
    confinement: str = 'unconfined'
    yield_curvature: str = 'first_yield'

    def __post_init__(self) -> None:
        if self.confinement not in CONFINEMENT_OPTIONS:
            raise ValueError(f'confinement must be one of {CONFINEMENT_OPTIONS}')
        if self.yield_curvature not in YIELD_CURVATURE_OPTIONS:
            raise ValueError(f'yield_curvature must be one of {YIELD_CURVATURE_OPTIONS}')

    def __call__(self, data: RCSectionData, c: ConcreteModel, s: SteelModel,
                 direction: Direction = Direction.Positive, axial: float = 0.) -> MomentCurvature:
        base = stress_block_moment_curvature(data, c, s, direction, axial)
        mom_y, phi_y, mom_c, phi_c = base.mom_y, base.phi_y, base.mom_c, base.phi_c

        core = _core(data, c, s, self.confinement)
        if core is not None:
            As_top, As_bot = _layers(data, direction)
            mom_cc, phi_cc = _confined_capacity_point(
                b=data.b, h=data.h, d_top=data.cover, d_bot=data.h - data.cover, As_top=As_top,
                As_bot=As_bot, core=core, E_s=s.E, fy_s=s.fy, es_u=s.epsilon_u, axial=axial
            )
            if phi_cc > phi_c:
                # strength: the larger between the unconfined capacity and the peak of the confined
                # section; deformation capacity: the confined limit
                mom_c, phi_c = max(mom_c, mom_cc), phi_cc

        if self.yield_curvature == 'nzsee':
            # NZSEE 2017 Eq. C5.3 (rectangular beams and columns) and Fig. C5.7: equivalent yield point
            # at the probable moment capacity
            phi_y = min(2.0 * s.epsilon_y / data.h, phi_c)
            mom_y = mom_c

        return MomentCurvature(mom_y=mom_y, mom_c=mom_c, phi_y=phi_y, phi_c=phi_c)


@dataclass(frozen=True)
class AnalyticMNDomain:
    """
    M-N domain from the capacity point at 41 axial loads (equilibrium of the section, NZSEE 2017
    C5.5.2.1 "standard theories for flexural strength", Park & Paulay 1975), with the confinement option

    Attributes:
        confinement: 'unconfined', 'confined' or 'auto'
        n_points: number of axial loads
    """
    confinement: str = 'unconfined'
    n_points: int = 41

    def __call__(self, data: RCSectionData, c: ConcreteModel, s: SteelModel,
                 direction: Direction = Direction.Positive) -> MNDomain:
        As_top, As_bot = _layers(data, direction)
        core = _core(data, c, s, self.confinement)
        n_max = c.fc * data.b * data.h + s.fy * (As_top + As_bot)
        if core is not None:
            n_max = max(n_max, core.fcc * core.b_c * core.h_c + s.fy * (As_top + As_bot))
        n_min = -s.fy * (As_top + As_bot)
        axial = list(np.linspace(n_min, n_max, self.n_points))
        moments = []
        for n in axial[1:-1]:
            m_u, _ = _capacity_point(b=data.b, h=data.h, d_top=data.cover, d_bot=data.h - data.cover,
                                     As_top=As_top, As_bot=As_bot, fc=c.fc, ec_0=c.epsilon_0, ec_u=c.epsilon_u,
                                     E_s=s.E, fy_s=s.fy, es_u=s.epsilon_u, axial=n)
            if core is not None:
                m, _ = _confined_capacity_point(b=data.b, h=data.h, d_top=data.cover, d_bot=data.h - data.cover,
                                                As_top=As_top, As_bot=As_bot, core=core, E_s=s.E, fy_s=s.fy,
                                                es_u=s.epsilon_u, axial=n)
                m = max(m, m_u)
            else:
                m = m_u
            moments.append(m)
        # pure tension and pure compression: steel couple only
        m_t = s.fy * (As_bot - As_top) * (0.5 * data.h - data.cover)
        return MNDomain(moment=[m_t] + moments + [-m_t], axial=[float(a) for a in axial])
