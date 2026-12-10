"""
Moment-rotation strategy with user options for yield rotation, bar buckling and shear envelope.

`CodeMomentRotation` builds the same idealised moment-rotation of `shear_interaction_moment_rotation`
(yielding point, capping point, cut by the degrading shear capacity) with:
- yield rotation: 'nzsee' (theta_y = phi_y Lc / 3, Lc = L / 2, NZSEE 2017 Eq. C5.13) or 'ntc2018'
  (NTC 2018 Circolare Eq. C8.7.2.7a: phi_y Lv / 3 + 0.0013 (1 + 1.5 h / Lv) + 0.13 phi_y db fy / sqrt(fc));
- capping rotation theta_y + (phi_u - phi_y) Lp with Lp from the section (NZSEE 2017 Eq. C5.12-C5.14 or,
  with the NTC 2018 hinge, Circolare Eq. C8.7.2.5 with gamma_el = 1);
- bar buckling of columns: 'none' or 'nzsee' (NZSEE 2017 Eq. C5.11, from Berry & Eberhard 2005);
- shear envelopes with intermediate points and with curvature or rotation ductility.
"""
import math
from dataclasses import dataclass

from src.elements.models.member_shear import cut_by_shear
from src.subassembly.common import flip_direction
from src.elements.protocols import ElementModel, End
from src.elements.results import MomentRotation
from src.enums import Direction, FailureType, SectionType

YIELD_ROTATION_OPTIONS = ('nzsee', 'ntc2018')
BAR_BUCKLING_OPTIONS = ('none', 'nzsee')


def nzsee_bar_buckling_rotation(section, L: float, axial: float) -> float:
    """
    Chord rotation at the onset of bar buckling of a column (NZSEE 2017 Eq. C5.11, after Berry &
    Eberhard 2005, calibrated on the drift ratio Delta / Lc):

        theta_bb = 0.0325 (1 + ke_bb rho_eff db / D) (1 - P / (Ag fc)) (1 + Lc / (10 D))

    ke_bb = 40 for rectangular columns, 0 if s > 6 db; rho_eff = rho_s fys / fc with the volumetric
    transverse ratio rho_s of a two-leg hoop on the core; D = section depth (Berry & Eberhard 2005; Del
    Vecchio et al. 2017 Securities House report); Lc = L / 2; P compressive axial load.
    """
    data = section.data
    db = data.eq_bar_diameter
    offset = max(data.cover - 0.5 * db, 0.0)
    b_c, h_c = data.b - 2.0 * offset, data.h - 2.0 * offset
    rho_s = data.Ast / (data.s * h_c) + data.Ast / (data.s * b_c) if data.s > 0 else 0.0
    rho_eff = rho_s * section.steel.fy / section.concrete.fc
    ke_bb = 40.0 if 0 < data.s <= 6.0 * db else 0.0
    nu = min(max(axial, 0.0) / (data.b * data.h * section.concrete.fc), 1.0)
    lc = 0.5 * L
    return 0.0325 * (1.0 + ke_bb * rho_eff * db / data.h) * (1.0 - nu) * (1.0 + lc / (10.0 * data.h))


def _first_crossing(curve, envelope):
    """First intersection (rotation, moment) of two polylines given as lists of (x, y), or None"""
    best = None
    for (x1, y1), (x2, y2) in zip(curve, curve[1:]):
        for (u1, v1), (u2, v2) in zip(envelope, envelope[1:]):
            lo, hi = max(min(x1, x2), min(u1, u2)), min(max(x1, x2), max(u1, u2))
            if lo > hi:
                continue
            fa = lambda x: y1 + (y2 - y1) * (x - x1) / (x2 - x1) if x2 != x1 else y1   # noqa: E731
            fb = lambda x: v1 + (v2 - v1) * (x - u1) / (u2 - u1) if u2 != u1 else v1   # noqa: E731
            d_lo, d_hi = fa(lo) - fb(lo), fa(hi) - fb(hi)
            if d_lo == 0:
                x = lo
            elif d_lo * d_hi > 0:
                continue
            else:
                x = lo + (hi - lo) * d_lo / (d_lo - d_hi)
            if best is None or x < best[0]:
                best = (x, fa(x))
    return best


@dataclass(frozen=True)
class CodeMomentRotation:
    """
    Moment-rotation strategy with the yield-rotation and bar-buckling options

    Attributes:
        yield_rotation: 'nzsee' or 'ntc2018'
        bar_buckling: 'none' or 'nzsee'
    """
    yield_rotation: str = 'nzsee'
    bar_buckling: str = 'none'

    def __post_init__(self) -> None:
        if self.yield_rotation not in YIELD_ROTATION_OPTIONS:
            raise ValueError(f'yield_rotation must be one of {YIELD_ROTATION_OPTIONS}')
        if self.bar_buckling not in BAR_BUCKLING_OPTIONS:
            raise ValueError(f'bar_buckling must be one of {BAR_BUCKLING_OPTIONS}')

    def yielding_rotation(self, section, L: float, phi_y: float) -> float:
        """Chord rotation at yielding [rad] of a member of clear length L in double bending"""
        lv = 0.5 * L
        if self.yield_rotation == 'ntc2018':
            fy, fc = section.steel.fy * 1e-3, section.concrete.fc * 1e-3
            return (phi_y * lv / 3.0 + 0.0013 * (1.0 + 1.5 * section.height / lv)
                    + 0.13 * phi_y * section.data.eq_bar_diameter * fy / math.sqrt(fc))
        return phi_y * lv / 3.0

    def __call__(self, element: ElementModel, end: End, direction: Direction, axial: float,
                 shear_interaction: bool) -> MomentRotation:
        section = element.section_at(end)
        L = element.length
        mc = section.moment_curvature(direction=direction, axial=axial)
        hinge = section.plastic_hinge_length(L)
        rot_y = self.yielding_rotation(section, L, mc.phi_y)
        rot_c = rot_y + hinge * (mc.phi_c - mc.phi_y)
        if self.bar_buckling == 'nzsee' and getattr(section, 'section_type', None) is SectionType.Column:
            rot_c = max(min(rot_c, nzsee_bar_buckling_rotation(section, L, axial)), rot_y)

        flexure = MomentRotation(mom_y=mc.mom_y, mom_c=mc.mom_c, rot_y=rot_y, rot_c=rot_c,
                                 failure=FailureType.Moment)
        if not shear_interaction:
            return flexure

        shear = section.shear_capacity(L=L, axial=axial)

        def rotation(mu: float) -> float:
            if shear.ductility == 'rotation':
                return mu * rot_y
            return rot_y + (mu - 1.0) * hinge * mc.phi_y

        # shear of the member from its equilibrium, (M_end + M_other) / L (see member_shear.py)
        points = [(rotation(mu), v) for mu, v in shear.polyline()]
        other = self(element, end, flip_direction(direction), axial, False)
        return cut_by_shear(flexure, other, L, [(0.0, points[0][1]), *points])
