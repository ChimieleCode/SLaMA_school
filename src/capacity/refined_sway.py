"""
Refined SLaMA (SLaMA_refined) of Gentile, Del Vecchio, Pampanin, Raffaele & Uva (2021), "Refinement and
validation of the Simple Lateral Mechanism Analysis (SLaMA) procedure for RC frames", J. Earthquake Eng. 25(14).

`refined_sidesway` returns the capacity curve of the governing mechanism:
- the storeys prone to a soft storey are recognised from the hierarchy of strength (Gentile 2017, PhD
  thesis, Sec. 3.2.3: column hinges at the top and at the bottom of the majority of the columns of the
  storey, counted, plus the majority weighted by strength); the column ends compete with the beams and the
  joint panel of the same node, at the gravity axial load;
- the Column-Sway of every recognised storey (Sec. 2.3.3, Eqs. 10-16, linear and uniform force profiles,
  Eq. 11 and Eq. 17) and the Refined Mixed-Sway (Sec. 2.3.2, displacement shape of Eq. 7, linear up to
  two storeys and parabolic above) are compared and the one with the lowest base shear governs
  (principle of plastic analysis, Gentile 2017 Sec. 2.5.1); without recognised storeys the Mixed-Sway
  governs.
The yield and ultimate drifts of the Mixed-Sway are the lowest over the subassemblies and the base
columns (Sec. 2.3.2); displacements are at the effective height (Eq. 8).

Selectable as `mechanism: refined_sidesway`.
"""
import numpy as np

from src.capacity.results import FrameCapacity
from src.elements.protocols import End
from src.enums import Direction, ElementType
from src.subassembly.common import flip_direction


def _displacement_shape(heights: list[float]) -> np.ndarray:
    """Normalised displacement shape, Gentile et al. (2021) Eq. 7"""
    h = np.array(heights, dtype=float)
    hn = h[-1]
    if len(h) <= 2:
        return h / hn
    return (4.0 / 3.0) * (h / hn) * (1.0 - h / (4.0 * hn))


def _effective(masses, heights, delta_y, delta_u):
    """m_eff, H_eff (Eq. 5) and displacements at the effective height (Eq. 8)"""
    m, h = np.array(masses, float), np.array(heights, float)
    m_eff = float(np.dot(m, delta_u) ** 2 / np.dot(m, delta_u ** 2))
    h_eff = float(np.dot(m * delta_u, h) / np.dot(m, delta_u))
    d_y = float(np.dot(m, delta_y ** 2) / np.dot(m, delta_y))
    d_u = float(np.dot(m, delta_u ** 2) / np.dot(m, delta_u))
    return m_eff, h_eff, d_y, d_u


def _column_end_is_weak(sub, column, direction: Direction) -> tuple[float, float]:
    """(column capacity, min(beams, joint)) at a node as Equivalent Column Moments, gravity axial load"""
    n_cols = sub.column_count
    n_beams = sub.beam_count
    col = column.section_at(End.I).moment_capacity(sub.axial)
    beams = []
    if sub.left_beam is not None:
        beams.append(sub.left_beam.moment_rotation(End.J, flip_direction(direction), 0.0, True).mom_c)
    if sub.right_beam is not None:
        beams.append(sub.right_beam.moment_rotation(End.I, direction, 0.0, True).mom_c)
    beam_ecm = sum(beams) / n_cols if n_beams else np.inf
    return col, min(beam_ecm, sub.joint_moment_capacity(sub.axial))


def soft_storeys(sub_factory, frame, direction: Direction = Direction.Positive) -> list[int]:
    """
    Storeys (1-indexed) prone to a soft storey. Two conditions, both required:
    - minimum criterion (Gentile 2017, PhD thesis, Sec. 3.2.3, p. 153: "a column hinge is predicted for the
      majority of the columns" of the storey): more than half of the columns weaker than min(beams, joint) at
      both ends (at the base of storey 1 the column always hinges);
    - strength-weighted majority: at the top and at the bottom of the storey, the sum over the verticals of the
      column capacities is lower than the sum of min(beams, joint).
    """
    def ends(floor: int, below: bool) -> list[tuple[float, float]]:
        out = []
        for v in range(frame.verticals):
            sub = sub_factory.get_subassembly(frame.get_node_id(floor=floor, vertical=v))
            column = sub.below_column if below else sub.above_column
            out.append(_column_end_is_weak(sub, column, direction))
        return out

    def is_soft(s: int) -> bool:
        top = ends(s, below=True)
        bot = None if s == 1 else ends(s - 1, below=False)
        hinged = sum(1 for v in range(frame.verticals)
                     if top[v][0] < top[v][1] and (bot is None or bot[v][0] < bot[v][1]))
        if hinged <= frame.verticals / 2:
            return False
        weighted = [top] if bot is None else [top, bot]
        return all(sum(c for c, _ in e) < sum(o for _, o in e) for e in weighted)

    return [s for s in range(1, frame.floors + 1) if is_soft(s)]


def refined_mixed_sidesway(sub_factory, frame, direction: Direction = Direction.Positive) -> FrameCapacity:
    """Refined Mixed-Sway, Gentile et al. (2021) Sec. 2.3.2"""
    caps = []
    for v in range(frame.verticals):
        sub = sub_factory.get_subassembly(frame.get_node_id(floor=0, vertical=v))
        mr = sub.above_column.moment_rotation(End.I, direction, sub.axial, True)
        caps.append({'moment': mr.mom_c, 'y': mr.rot_y, 'u': mr.rot_c, 'k': 1, 'node': sub.node})
    n_nodes = frame.verticals * (frame.floors + 1)
    for node in range(frame.verticals, n_nodes):
        sub = sub_factory.get_subassembly(node)
        h = sub.get_hierarchy(direction=direction)
        caps.append({'moment': h.beam_eq, 'y': h.rot_y, 'u': h.rot_c, 'k': frame.get_node_floor(node), 'node': node})
    by_node = {c['node']: c for c in caps}
    dn = np.zeros(n_nodes)
    for node in range(frame.verticals, n_nodes):
        sub = sub_factory.get_subassembly(node)
        m = by_node[node]['moment']
        if sub.left_beam is not None:
            dn[node] += direction * (by_node[node - 1]['moment'] + m) / sub.left_beam.length
        if sub.right_beam is not None:
            dn[node] -= direction * (by_node[node + 1]['moment'] + m) / sub.right_beam.length
    base_dn = [sum(dn[i::frame.verticals]) for i in range(frame.verticals)]
    otm = float(direction * sum(d * x for d, x in zip(base_dn, frame.get_lengths()))
                + sum(by_node[frame.get_node_id(floor=0, vertical=v)]['moment'] for v in range(frame.verticals)))
    heights = frame.get_heights()
    shape = _displacement_shape(heights)
    drift = np.diff(np.concatenate(([0.0], shape))) / np.diff(np.array([0.0] + heights))
    ry = min(c['y'] for c in caps)
    ky = min(c['k'] for c in caps if np.isclose(c['y'], ry))
    ru = min(c['u'] for c in caps)
    ku = min(c['k'] for c in caps if np.isclose(c['u'], ru))
    delta_y, delta_u = shape * ry / drift[ky - 1], shape * ru / drift[ku - 1]
    m_eff, h_eff, d_y, d_u = _effective(frame.masses, heights, delta_y, delta_u)
    v = otm / h_eff
    return FrameCapacity(name='Refined Mixed Sidesway', mass=m_eff, base_shear=[0.0, v, v], disp=[0.0, d_y, d_u],
                         profile_y=delta_y.tolist(), profile_u=delta_u.tolist())


def _subassembly_storey_stiffness(sub_factory, frame, storey: int, direction: Direction) -> float:
    """
    Secant-to-yield lateral stiffness of a storey [kN/m] from the subassembly stiffness of Matteoni et al. (2023,
    Eq. 1, `Subassembly.get_stiffness`, kNm/rad per beam) instead of Gentile et al. (2021) Eq. 15 (columns only).
    Same assumptions as the mixed sway of Matteoni et al.: every node rotates with the storey drift; the node
    moment (stiffness x drift x number of beams, column-equivalent) is shared equally between the column above
    and the column below (all of it to the column below at the roof); base columns: yield moment / yield
    rotation at their bottom end. Storey shear x clear height = sum of the column end moments of the storey.
    """
    from src.capacity.common import base_column_capacity
    k_m = 0.0                       # sum of the column end moments of the storey per unit drift [kNm/rad]
    for v in range(frame.verticals):
        if storey == 1:
            c = base_column_capacity(sub_factory, frame, v, direction)
            k_m += c.moment / c.yielding
        else:
            sub = sub_factory.get_subassembly(frame.get_node_id(floor=storey - 1, vertical=v))
            k_m += 0.5 * sub.beam_count * sub.get_stiffness(direction=direction)
        top = sub_factory.get_subassembly(frame.get_node_id(floor=storey, vertical=v))
        share = 1.0 if top.above_column is None else 0.5
        k_m += share * top.beam_count * top.get_stiffness(direction=direction)
    h = float(np.diff([0.0] + frame.get_heights())[storey - 1])
    return k_m / h ** 2             # V = k_m * theta / h and theta = delta / h


def refined_column_sidesway(sub_factory, frame, storey: int, direction: Direction = Direction.Positive,
                            force_profile: str = 'linear', storey_stiffness: str = 'gentile') -> FrameCapacity:
    """Column-Sway of storey s, Gentile et al. (2021) Sec. 2.3.3, Eqs. 10-17

    storey_stiffness: 'gentile' (Eq. 15, 12 EI / h^2 of the columns) or 'subassembly' (Matteoni et al. 2023
    subassembly stiffness, `_subassembly_storey_stiffness`) for the yield drift of the storeys other than s.
    """
    s = storey
    heights = frame.get_heights()
    h_int = np.diff([0.0] + heights)
    m_top = m_bot = 0.0
    rot_y, rot_u, hb_top, hb_bot = [], [], [], []
    for v in range(frame.verticals):
        sub_bot = sub_factory.get_subassembly(frame.get_node_id(floor=s - 1, vertical=v))
        sub_top = sub_factory.get_subassembly(frame.get_node_id(floor=s, vertical=v))
        col = sub_bot.above_column
        mr_b = col.moment_rotation(End.I, direction, sub_top.axial, True)
        mr_t = col.moment_rotation(End.J, flip_direction(direction), sub_top.axial, True)
        mb, yb, ub = mr_b.mom_c, mr_b.rot_y, mr_b.rot_c
        mt, yt, ut = mr_t.mom_c, mr_t.rot_y, mr_t.rot_c
        # a joint weaker than the column end caps it (Equivalent Column Moment of the joint)
        for which, sub in (('b', sub_bot), ('t', sub_top)):
            if which == 'b' and s == 1:
                continue
            h = sub.get_hierarchy(direction=direction)
            if h.weakest is ElementType.Joint:
                ecm = h.beam_eq * sub.beam_count / sub.column_count
                if which == 'b' and ecm < mb:
                    mb, yb, ub = ecm, h.rot_y, h.rot_c
                if which == 't' and ecm < mt:
                    mt, yt, ut = ecm, h.rot_y, h.rot_c
        m_bot, m_top = m_bot + mb, m_top + mt
        rot_y += [yb, yt]
        rot_u += [ub, ut]
        hb_top += [b.section_at(End.I).height for b in (sub_top.left_beam, sub_top.right_beam) if b is not None]
        if s > 1:
            hb_bot += [b.section_at(End.I).height for b in (sub_bot.left_beam, sub_bot.right_beam) if b is not None]
    l_clear = float(h_int[s - 1]) - 0.5 * (np.mean(hb_top) if hb_top else 0.0) - 0.5 * (np.mean(hb_bot) if hb_bot else 0.0)
    v_int = (m_top + m_bot) / l_clear                                                       # Eq. 10
    f_unit = np.full(frame.floors, 1.0 / frame.floors) if force_profile == 'uniform' \
        else np.array(frame.floor_forces_distribution, float)                              # Eqs. 11, 17
    v_unit = np.cumsum(f_unit[::-1])[::-1]
    v_base = float(v_int / v_unit[s - 1])
    ty, tu = min(rot_y), min(rot_u)
    theta_y = np.zeros(frame.floors)
    for i in range(1, frame.floors + 1):
        if i == s:
            theta_y[i - 1] = ty
            continue
        if storey_stiffness == 'subassembly':
            k_sub = _subassembly_storey_stiffness(sub_factory, frame, i, direction)
            theta_y[i - 1] = v_unit[i - 1] * v_base / (k_sub * h_int[i - 1])
            continue
        k = 0.0                                                   # secant-to-yield storey stiffness (Eq. 15)
        for v in range(frame.verticals):
            sub_b = sub_factory.get_subassembly(frame.get_node_id(floor=i - 1, vertical=v))
            sub_t = sub_factory.get_subassembly(frame.get_node_id(floor=i, vertical=v))
            mc = sub_b.above_column.section_at(End.I).moment_curvature(direction, sub_t.axial)
            k += 12.0 * mc.mom_y / mc.phi_y
        theta_y[i - 1] = v_unit[i - 1] * v_base / (k / h_int[i - 1] ** 2)
    delta_y = np.cumsum(theta_y * h_int)                                                    # Eq. 14
    delta_p = np.zeros(frame.floors)
    delta_p[s - 1:] = (tu - ty) * h_int[s - 1]                                             # Eq. 16
    m_eff, h_eff, d_y, d_u = _effective(frame.masses, heights, delta_y, delta_y + delta_p)
    return FrameCapacity(name=f'Refined Column Sidesway (storey {s}, {force_profile} forces)', mass=m_eff,
                         base_shear=[0.0, v_base, v_base], disp=[0.0, d_y, d_u],
                         profile_y=delta_y.tolist(), profile_u=(delta_y + delta_p).tolist())


def refined_sidesway(sub_factory, frame, direction: Direction = Direction.Positive) -> FrameCapacity:
    """Governing mechanism of the refined SLaMA, SLaMA_refined (see the module docstring)"""
    curves = [refined_mixed_sidesway(sub_factory, frame, direction)]
    curves += [refined_column_sidesway(sub_factory, frame, s, direction, p)
               for s in soft_storeys(sub_factory, frame, direction) for p in ('linear', 'uniform')]
    return min(curves, key=lambda c: (round(c.base_shear[-1], 6), c.disp[-1]))
