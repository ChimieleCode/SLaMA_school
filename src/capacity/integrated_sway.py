"""
SLaMA_integrated (mechanism `integrated_sidesway`): the yield point of SLaMA_stiffness (subassembly stiffness
of Matteoni et al. 2023), the displacement shape of Gentile et al. (2021) Eq. 7 from five storeys up, and the
Column-Sway of the storeys recognised as soft (refined SLaMA, Gentile et al. 2021), the mechanism with the
lowest ultimate base shear governing.

Mixed part (Matteoni, Pedone, D'Amore & Pampanin 2023, COMPDYN, Sec. 3.2, as `mixed_sidesway_sub_stiff`):
- yield rotation: the lowest among the base columns (their yield rotation) and the subassemblies (moment over
  the stiffness of Eq. 1, `subassembly.stiffness`); at that rotation every subassembly carries
  rotation x stiffness and every base column rotation / yield rotation x moment;
- ultimate rotation: the lowest ultimate rotation of base columns and subassemblies, full moments.
Displacement shape:
- frames with fewer than PARABOLIC_MIN_FLOORS floors: linear profile, displacement = rotation x the height of
  the resultant of the SLaMA forces, base shear = overturning moment over that height (as `mixed_sidesway`);
- from PARABOLIC_MIN_FLOORS floors up: shape of Gentile et al. (2021) Eq. 7, the governing rotation is the drift
  of the storey of the governing element, displacements and effective height from Eqs. 5 and 8.
  Gentile et al. use the parabolic shape above two storeys; here the linear profile is kept up to four
  storeys and the parabolic one is used from five storeys up.
Storey mechanisms: the storeys recognised as soft by the hierarchy of strength of Gentile (2017, Sec. 3.2.3,
`soft_storeys`, majority of the columns hinged at both ends, counted, and strength-weighted majority of the
column ends); for each, the Column-Sway of Gentile et al. (2021) (Eqs. 10-17, linear and uniform force
profiles, displacement profile of Eqs. 14 and 16), with the yield displacement of the storeys other than the
soft one from the subassembly stiffness of Matteoni et al. (2023) (`storey_stiffness='subassembly'` of
`refined_column_sidesway`) instead of Gentile's Eq. 15 (columns only, rigid beams). The mechanism with the lowest ultimate base shear governs.
Limitation: a storey mechanism whose column ends are stronger than the beams under the equal split of the
node moment is not recognised.
Every curve carries its floor displacement profile at yield and at ultimate (`profile_y`, `profile_u`).
"""
import math
from dataclasses import replace

import numpy as np

from src.capacity.common import overturning_moment
from src.capacity.refined_sway import _effective, refined_column_sidesway, soft_storeys
from src.capacity.results import FrameCapacity
from src.elements.protocols import End
from src.enums import Direction

PARABOLIC_MIN_FLOORS = 5


def _shape(heights: list[float]) -> np.ndarray:
    """Gentile et al. (2021) Eq. 7 from PARABOLIC_MIN_FLOORS floors up, linear below"""
    h = np.array(heights, dtype=float)
    hn = h[-1]
    if len(h) < PARABOLIC_MIN_FLOORS:
        return h / hn
    return (4.0 / 3.0) * (h / hn) * (1.0 - h / (4.0 * hn))


def mechanism_axial(sub, direction: Direction = Direction.Positive) -> float:
    """
    Column axial load [kN] at the mechanism of the node, N = Ng - dN M (M: Equivalent Column Moment of the
    weakest element of the hierarchy): the same value the OpenSees export gives the columns
    (`src.export.opensees.slama_axial_loads`), so that both models read the column capacity at one axial load.
    """
    h = sub.get_hierarchy(direction=direction)
    cap = h.beam_eq * sub.beam_count / sub.column_count
    dn = sub.delta_axial if direction is Direction.Positive else -sub.delta_axial
    n = sub.axial - dn * cap if math.isfinite(cap) else sub.axial
    return max(n, 0.0) if sub.axial > 0 else n


def _base_column(sub_factory, frame, vertical: int, direction: Direction):
    """Base column of a vertical at the mechanism axial load of the first-floor node, as in the OpenSees
    model (the classical mechanism reads it at the gravity load)"""
    base = sub_factory.get_subassembly(frame.get_node_id(floor=0, vertical=vertical))
    first = sub_factory.get_subassembly(frame.get_node_id(floor=1, vertical=vertical))
    mr = base.above_column.moment_rotation(End.I, direction=direction, axial=mechanism_axial(first, direction),
                                           shear_interaction=True)
    return mr.mom_c, mr.rot_y, mr.rot_c


def integrated_mixed_sidesway(sub_factory, frame, direction: Direction = Direction.Positive) -> FrameCapacity:
    """
    Mixed sidesway with the subassembly-stiffness yield point and the shape of `_shape`.

    At a frame rotation theta every subassembly carries min(K_sub theta, M) and every base column
    min(theta / theta_y M, M): when the ultimate rotation comes soon after the yield one,
    or before it (brittle member), the ultimate base shear is the one actually reached, not the full mechanism.
    """
    nv = frame.verticals
    caps = []      # (moment at ultimate, yield rotation, ultimate rotation, stiffness or None, storey)
    for v in range(nv):
        m, ry_c, ru_c = _base_column(sub_factory, frame, v, direction)
        caps.append((m, ry_c, ru_c, None, 1))
    for node in range(nv, frame.get_node_count()):
        sub = sub_factory.get_subassembly(node)
        h = sub.get_hierarchy(direction=direction)
        k = sub.get_stiffness(direction=direction)
        caps.append((h.beam_eq, h.beam_eq / k, h.rot_c, k, frame.get_node_floor(node)))

    def moments(theta: float) -> list[float]:
        return [min(c[0], theta / c[1] * c[0]) if c[3] is None else min(c[0], theta * c[3]) for c in caps]

    ry = min(c[1] for c in caps)
    ru = min(c[2] for c in caps)
    ku = min(c[4] for c in caps if np.isclose(c[2], ru))
    brittle = ru <= ry                       # a member fails before the frame yields: elastic branch only
    if brittle:
        ry = ru
    ky = ku if brittle else min(c[4] for c in caps if np.isclose(c[1], ry))
    otm_y = overturning_moment(sub_factory, frame, direction, moments(ry))
    otm_u = overturning_moment(sub_factory, frame, direction, moments(ru))
    heights = frame.get_heights()
    if len(heights) < PARABOLIC_MIN_FLOORS:
        he = frame.forces_effective_height
        return FrameCapacity(name='SLaMA_integrated (Mixed Sidesway)', mass=frame.get_effective_mass(),
                             base_shear=[0.0, otm_y / he, otm_u / he], disp=[0.0, ry * he, ru * he],
                             profile_y=[ry * h for h in heights], profile_u=[ru * h for h in heights])
    shape = _shape(heights)
    drift = np.diff(np.concatenate(([0.0], shape))) / np.diff(np.array([0.0] + heights))
    delta_y, delta_u = shape * ry / drift[ky - 1], shape * ru / drift[ku - 1]
    m_eff, h_eff, d_y, d_u = _effective(frame.masses, heights, delta_y, delta_u)
    return FrameCapacity(name='SLaMA_integrated (Mixed Sidesway)', mass=m_eff,
                         base_shear=[0.0, otm_y / h_eff, otm_u / h_eff], disp=[0.0, d_y, d_u],
                         profile_y=delta_y.tolist(), profile_u=delta_u.tolist())


def integrated_sidesway(sub_factory, frame, direction: Direction = Direction.Positive) -> FrameCapacity:
    """Governing mechanism of SLaMA_integrated, named after it: mixed sidesway or Column-Sway of a recognised
    soft storey"""
    curves = [integrated_mixed_sidesway(sub_factory, frame, direction)]
    curves += [refined_column_sidesway(sub_factory, frame, s, direction, p, storey_stiffness='subassembly')
               for s in soft_storeys(sub_factory, frame, direction) for p in ('linear', 'uniform')]
    governing = min(curves, key=lambda c: (round(c.base_shear[-1], 6), c.disp[-1]))
    if governing.name.startswith('SLaMA_integrated'):
        return governing
    return replace(governing, name='SLaMA_integrated (' + governing.name.removeprefix('Refined ') + ')')
