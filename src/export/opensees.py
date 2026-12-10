"""
Export of the SLaMA frame to an OpenSees 3D model (Tcl and OpenSeesPy), with the member
properties computed by the SLaMA engine, pushover analysis and post-processing.

Every property comes from the SLaMA strategies selected in the
analysis options, so the OpenSees model follows the same modelling choices. Modelling rules:
- 3D model (ndm 3, ndf 6); the frame lies in the global X-Z plane (out-of-plane DOFs restrained),
  so that the same builder can be extended to the building assembled from frames in X and Y;
- rigid floor diaphragm (rigidDiaphragm, master node per floor carrying mass and pushover load);
- rigid ends from the joint centre to the member faces (hc/2 for beams, hb/2 for columns);
- fixed base; P-Delta geometric transformation for the columns (OpenSees only, not in SLaMA);
- members (default 'secant'): elastic element with the secant-to-yield stiffness
  EI_eff = My Lclear / (6 theta_y), with My and theta_y of the SLaMA moment-rotation strategy selected in
  the options (theta_y of NZSEE 2017 Eq. C5.13 or of NTC 2018 Circolare Eq. C8.7.2.7a), so that OpenSees and
  the SLaMA share the same yield rotation; zeroLengthSection hinges (section Aggregator: P, Vy, Vz, My, Mz,
  T) at both ends. Elastic element (n + 1) / n EI_eff with n = 10 (Ibarra & Krawinkler 2005) and EI_eff of
  the stiffer sign; the hinge of each sign yields at theta_y - My Lclear / (6 EI_el), so that the member
  rotation at My is the SLaMA theta_y of that sign also for asymmetric beams. Option 'trilinear': gross EI with a
  cracking point in the hinge, same yield rotations;
- flexural hinge backbone (Hysteretic): yielding (My, theta_y), ultimate (Mu, theta_u of the
  SLaMA), linear degradation to Mr = 0.1 Mu over the
  post-capping rotation of Haselton et al. (2016), theta_pc = 0.76 0.031^nu (0.02 + 40 rho_sh)^1.02
  <= 0.10 (as Ozsarac et al., GEM); pinching as Ozsarac: beams (0.8, 0.2, beta 0.85), columns none;
- shear (beams and columns): LimitState material with a ThreePoint limit curve built from the
  SLaMA shear envelope of the selected shear model (curvature ductility converted to chord rotation
  with the plastic hinge length, or rotation ductility times theta_y);
- beam-column joints: Pampanin et al. scissors model (rotational spring between coincident nodes),
  Equivalent Column Moment - drift backbone of the SLaMA joint model (cracking and yielding/ultimate
  rotations of the joint model), joint-centre moment from the SLaMA conversion, residual 35% at 1.5 theta_u;
- axial loads of column and joint springs: from the SLaMA (default, 'slama': N = Ng - dN M at
  the intersection of the axial-load demand line with the governing capacity of the
  sub-assembly), from a previous pushover ('iteration'), or gravity ('gravity');
- analysis: gravity, then displacement-controlled pushover (linear or uniform force profile);
  Newton with EnergyIncr test and fallback algorithms; the analysis continues with degradation
  until 80% of the peak base shear (or the target drift).
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import dataclasses

from src.elements.protocols import End
from src.enums import Direction, NodeType

N_IK = 10.0            # Ibarra & Krawinkler (2005) stiffness factor of the hinges
RIGID = 100.0          # multiplier of the stiffness of rigid links / rigid section components
RES_M = 0.10           # residual moment ratio Mr / Mu (Haselton et al. 2016, as Ozsarac)
RES_J = 0.35           # residual ratio of the joints (Ozsarac modified; Pampanin et al. 2002)
PINCH_BEAM = (0.8, 0.2, 0.0, 0.0, 0.85)
PINCH_COL = (1.0, 1.0, 0.0, 0.0, 0.0)
OUT_OF_PLANE = (0, 1, 0, 1, 0, 1)   # frame in X-Z: restrain uy, rx, rz


class _Model:
    def __init__(self) -> None:
        self.cmds: List[Tuple] = []
        self.node_tag = 0
        self.ele_tag = 0
        self.mat_tag = 0
        self.sec_tag = 0
        self.curve_tag = 0
        self.info: Dict = {'springs': [], 'floors': [], 'base_nodes': [], 'columns': [], 'shear': []}

    def cmd(self, *args) -> None:
        self.cmds.append(args)

    def node(self, x: float, y: float, z: float, fix=None) -> int:
        self.node_tag += 1
        self.cmd('node', self.node_tag, round(x, 6), round(y, 6), round(z, 6))
        if fix is not None:
            self.cmd('fix', self.node_tag, *fix)
        return self.node_tag

    def mat(self, *args) -> int:
        self.mat_tag += 1
        self.cmd('uniaxialMaterial', args[0], self.mat_tag, *args[1:])
        return self.mat_tag

    def ele(self, *args) -> int:
        self.ele_tag += 1
        self.cmd('element', args[0], self.ele_tag, *args[1:])
        return self.ele_tag


def _round_sig(x: float, n: int = 9) -> float:
    return float(f'{x:.{n}g}')


def _hysteretic(m: _Model, pos: List[Tuple[float, float]], neg: List[Tuple[float, float]], pinch) -> int:
    args = []
    for f, d in pos:
        args += [_round_sig(f), _round_sig(d)]
    for f, d in neg:
        args += [_round_sig(-f), _round_sig(-d)]
    return m.mat('Hysteretic', *args, *pinch)


def _hysteretic_sm(m: _Model, pos: List[Tuple[float, float]], neg: List[Tuple[float, float]], pinch) -> int:
    """HystereticSM (Mazzoni 2023): multi-point envelope (cracking, yielding, capping, residual)."""
    env_p = sum(([_round_sig(f), _round_sig(d)] for f, d in pos), [])
    env_n = sum(([_round_sig(-f), _round_sig(-d)] for f, d in neg), [])
    return m.mat('HystereticSM', '-posEnv', *env_p, '-negEnv', *env_n, '-pinch', pinch[0], pinch[1],
                 '-damage', pinch[2], pinch[3], '-beta', pinch[4])


def _theta_pc(nu: float, rho_sh: float) -> float:
    """Post-capping rotation capacity, Haselton et al. (2016), Eq. 8, <= 0.10 rad."""
    return min(0.10, 0.76 * 0.031 ** max(nu, 0.0) * (0.02 + 40.0 * rho_sh) ** 1.02)


def slama_axial_loads(frame, factory, direction: Direction = Direction.Positive) -> Dict[str, float]:
    """
    Axial load of every column (label 'C<storey>-<vertical>') at the governing mechanism of the
    sub-assembly at its top end, from the SLaMA axial-load demand line: N = Ng - dN M, with M the
    capacity (Equivalent Column Moment) of the weakest element of the hierarchy.
    """
    from src.capacity.integrated_sway import mechanism_axial      # same value as SLaMA_integrated
    return {f'C{f}-{v}': mechanism_axial(factory.get_subassembly(frame.get_node_id(floor=f, vertical=v)), direction)
            for f in range(1, frame.floors + 1) for v in range(frame.verticals)}


def build_model(frame, factory, direction: Direction = Direction.Positive, force_profile: str = 'linear',
                target_drift: float = 0.05, n_steps: int = 500, axial: Dict[str, float] | None = None,
                shear_model: str = 'limitstate', p_delta: bool = True, stiffness: str = 'secant') -> _Model:
    """
    Builds the command list of the 3D OpenSees model and of the pushover pattern.

    stiffness: 'secant' (elastic element with the secant-to-yield stiffness of the SLaMA) or 'trilinear'
    (gross elastic stiffness up to first cracking, Mcr = (fr + N / A) Ig / (h / 2) with the modulus of
    rupture fr = 0.62 sqrt(fc) of NZS 3101:2006 Eq. 5-2, then the hinge reaches the SLaMA yield rotation
    at My: the trilinear moment-curvature of the numerical models of Gentile et al. 2021, Sec. 3.3).
    """
    axial = axial or {}
    m = _Model()
    m.cmd('wipe')
    m.cmd('model', 'basic', '-ndm', 3, '-ndf', 6)
    L = frame.get_lengths()
    H = [0.0] + frame.get_heights()
    nf, nv = frame.floors, frame.verticals
    top_sub = factory.get_subassembly(frame.get_node_id(floor=1, vertical=0))
    rigid_joints = math.isinf(top_sub.joint_moment_capacity(top_sub.axial))
    m.cmd('geomTransf', 'PDelta' if p_delta else 'Linear', 1, 1.0, 0.0, 0.0)      # columns: local x = Z, local z = X
    m.cmd('geomTransf', 'Linear', 2, 0.0, 0.0, 1.0)      # beams: local x = X, local z = Z
    rigid = m.mat('Elastic', 1.0e10)

    # ---- joint nodes: column side (C) and beam side (B) ----
    C, B = {}, {}
    for f in range(nf + 1):
        for v in range(nv):
            if f == 0:
                C[(f, v)] = m.node(L[v], 0.0, H[f], (1, 1, 1, 1, 1, 1))
                m.info['base_nodes'].append(C[(f, v)])
                B[(f, v)] = C[(f, v)]
            else:
                C[(f, v)] = m.node(L[v], 0.0, H[f], (0, 0, 0, 1, 0, 0))      # diaphragm slave: rx only
                B[(f, v)] = C[(f, v)] if rigid_joints else m.node(L[v], 0.0, H[f], (0, 0, 0, 1, 0, 0))

    def member(n_i, n_j, xi, xj, off_i, off_j, element, n_ax: float, kind: str, label: str) -> None:
        sec = element.section_at(End.I)
        sd = sec.data
        dx, dz = xj[0] - xi[0], xj[2] - xi[2]
        length = math.hypot(dx, dz)
        ux, uz = dx / length, dz / length
        clear = length - off_i - off_j
        E = sec.concrete.E
        G = E / 2.4
        A = sec.width * sec.height
        J = 0.14 * sd.b * sd.h ** 3 if sd.h >= sd.b else 0.14 * sd.h * sd.b ** 3
        mr_p = element.moment_rotation(End.I, Direction.Positive, n_ax, False)
        mr_n = element.moment_rotation(End.I, Direction.Negative, n_ax, False)
        # secant-to-yield stiffness of each sign; the elastic element takes the stiffer one and the hinge of the
        # softer sign adds the rest of its yield rotation (backbone below)
        ei_eff = max(mr_p.mom_y * clear / (6.0 * mr_p.rot_y), mr_n.mom_y * clear / (6.0 * mr_n.rot_y))
        if stiffness == 'trilinear':
            ei_base = max(E * sd.b * sd.h ** 3 / 12.0, ei_eff)
            fr = 0.62 * math.sqrt(sec.concrete.fc * 1e-3) * 1e3
            m_cr = max(fr + max(n_ax, 0.0) / A, 0.0) * (sd.b * sd.h ** 3 / 12.0) / (0.5 * sd.h)
        else:
            ei_base, m_cr = ei_eff, None
        ei_el = (N_IK + 1.0) / N_IK * ei_base
        k_h = N_IK * 6.0 * ei_base / clear
        nu = max(n_ax, 0.0) / (A * sec.concrete.fc) if kind == 'column' else 0.0
        rho_sh = sd.Ast / (sd.s * sd.b) if sd.s > 0 else 0.0
        th_pc = _theta_pc(nu, rho_sh)
        if m_cr is not None and m_cr >= 0.9 * min(mr_p.mom_y, mr_n.mom_y):
            m_cr = None             # cracking too close to yielding: bilinear spring

        def backbone(mr, d):
            my = mr.mom_y
            mu = max(mr.mom_c, my * 1.0001)
            pts = []
            if m_cr is not None:
                tc = m_cr / k_h
                # total member rotation at My equal to the SLaMA theta_y: hinge part = theta_y - element part
                t1 = max(mr.rot_y - my * clear / (6.0 * ei_el), 1.05 * tc * my / m_cr)
                pts.append((m_cr, tc))
            else:
                # member rotation at My = SLaMA theta_y of this sign: hinge part = theta_y - element part
                # (= theta_y / (n + 1) for the stiffer sign)
                t1 = max(mr.rot_y - my * clear / (6.0 * ei_el), 0.05 * my / k_h)
            # plastic rotation of the SLaMA in the hinge, minus the extra elastic rotation of the
            # element between My and Mu (Ibarra & Krawinkler 2005)
            t2 = t1 + max(mr.rot_c - mr.rot_y - (mu - my) * clear / (6.0 * ei_el), 1e-5)
            t3 = t2 + th_pc
            pts += [(my, t1), (mu, t2), (RES_M * mu, t3)]
            return pts, t1, t2

        pts_p, y_p, u_p = backbone(mr_p, Direction.Positive)
        pts_n, y_n, u_n = backbone(mr_n, Direction.Negative)
        pinch = PINCH_BEAM if kind == 'beam' else PINCH_COL
        # nodes
        free = OUT_OF_PLANE
        fi = m.node(xi[0] + ux * off_i, 0.0, xi[2] + uz * off_i, free) if off_i > 0 else n_i
        fj = m.node(xj[0] - ux * off_j, 0.0, xj[2] - uz * off_j, free) if off_j > 0 else n_j
        tr = 1 if kind == 'column' else 2
        for a, b_ in ((n_i, fi), (fj, n_j)):
            if a != b_:
                m.ele('elasticBeamColumn', a, b_, _round_sig(A), _round_sig(E * RIGID), _round_sig(G), _round_sig(J * RIGID),
                      _round_sig(ei_el / E * RIGID), _round_sig(ei_el / E * RIGID), tr)
        hi = m.node(xi[0] + ux * off_i, 0.0, xi[2] + uz * off_i, free)
        hj = m.node(xj[0] - ux * off_j, 0.0, xj[2] - uz * off_j, free)
        el = m.ele('elasticBeamColumn', hi, hj, _round_sig(A), _round_sig(E), _round_sig(G), _round_sig(J), _round_sig(ei_el / E), _round_sig(ei_el / E), tr)
        if kind == 'column':
            m.info['columns'].append({'label': label, 'ele': el, 'N0': n_ax})
        # shear spring material: one per end (curve on the rotation of the flexural spring of that end)
        sh = sec.shear_capacity(element.length, n_ax)
        k_sh = RIGID * 12.0 * ei_eff / clear ** 2
        lp = sec.plastic_hinge_length(element.length)
        phi_y = sec.moment_curvature(Direction.Positive, n_ax).phi_y

        poly = sh.polyline()

        def curve(theta_y: float):
            """ThreePoint points (rotation, V) of the shear envelope with the ductility converted to chord rotation
            as the SLaMA moment-rotation strategies (rotation ductility x theta_y, or theta_y + (mu - 1) Lp phi_y)"""
            def th(mu: float) -> float:
                if sh.ductility == 'rotation':
                    return mu * theta_y
                return theta_y + (mu - 1) * lp * phi_y
            th1, th2 = th(poly[0][0]), th(poly[-1][0])
            x3 = max(th2, 1.001 * th1)
            if len(poly) > 2:
                # plateau at the undamaged strength up to the start of the degradation, then a line to the residual
                # strength; with an intermediate point (NTC 2018 at mu = 3) the line goes through it and reaches the
                # residual strength earlier: exact up to that point, conservative after it
                th_m, v_m = th(poly[1][0]), poly[1][1]
                if sh.cap_undamaged > v_m > sh.cap_residual and th_m > th1:
                    x3 = th1 + (sh.cap_undamaged - sh.cap_residual) * (th_m - th1) / (sh.cap_undamaged - v_m)
            return [(0.0, sh.cap_undamaged), (th1, sh.cap_undamaged), (x3, sh.cap_residual)]

        # Yield rotation of the branch each end reaches under the push: end i reads the Positive branch, end j
        # the Negative one (beams: i sagging, j hogging; columns: i positive, j negative), with hinge yield
        # rotation y_p / y_n
        kdeg = -sh.cap_undamaged / (0.02 * clear)
        v0 = sh.cap_undamaged
        pts_sh = [(v0, v0 / k_sh), (3.0 * v0, 3.0 * v0 / k_sh), (10.0 * v0, 10.0 * v0 / k_sh)]   # elastic: the curve governs
        end_yield = {'i': (mr_p.rot_y, y_p), 'j': (mr_n.rot_y, y_n)}

        def shear_material(joint_node: int, member_node: int, end: str) -> int:
            """
            Shear material of one end (beams and columns). The ThreePoint curve (defType 2,
            deform = |u_J(dof) - u_I(dof)| / |x_J(perp) - x_I(perp)|, OpenSees ThreePointCurve::checkElementState)
            reads the rotation of the flexural spring of the same end: ndJ = joint-side node of the spring, ndI =
            auxiliary node 1 m away along Y that follows the rotation ry of the member-side node (equalDOF on ry,
            the other DOFs fixed), dof 5, perp 2. The SLaMA envelope, in chord rotation theta = theta_y + plastic
            rotation, is shifted to the spring rotation: x_spring = theta - theta_y + t1 (t1: spring rotation at My),
            so the shear degrades at the plastic hinge rotation of the SLaMA, whatever the elastic rotation of the
            member in the frame.
            """
            if shear_model != 'limitstate':
                return m.mat('Elastic', _round_sig(k_sh))
            m.curve_tag += 1
            ct = m.curve_tag
            crd = next(c for c in reversed(m.cmds) if c[0] == 'node' and c[1] == member_node)
            aux = m.node(crd[2], crd[3] + 1.0, crd[4], (1, 1, 1, 1, 0, 1))
            m.cmd('equalDOF', member_node, aux, 5)
            ty, t1 = end_yield[end]
            pts = [(max(x - ty + t1, 0.0) if k else 0.0, y) for k, (x, y) in enumerate(curve(ty))]
            m.cmd('limitCurve', 'ThreePoint', ct, el, *sum(([_round_sig(x), _round_sig(y)] for x, y in pts), []),
                  _round_sig(kdeg), _round_sig(sh.cap_residual), 2, 0, aux, joint_node, 5, 2)
            return m.mat('LimitState', *sum(([_round_sig(f), _round_sig(d)] for f, d in pts_sh), []),
                         *sum(([_round_sig(-f), _round_sig(-d)] for f, d in pts_sh), []), 0.4, 0.3, 0.003, 0.0, 0.0, ct, 2)

        # post-processing check on the spring at end i: SLaMA chord rotation = |spring| - t1 + theta_y
        ty_i, t1_i = end_yield['i']
        p_i = curve(ty_i)
        m.info['shear'].append({'member': label, 'ele': el, 'V0': sh.cap_undamaged, 'Vr': sh.cap_residual,
                                'th1': p_i[1][0], 'th2': p_i[2][0], 'theta_y': ty_i, 't1': t1_i})
        # Which branch of the backbone each sign of spring rotation reads. The SLaMA reads,
        # for a push in +X, end I with the Positive moment (tension on the As face: sagging at the left end of a
        # beam, windward face at the bottom of a column) and end J with the Negative one. With the springs from
        # joint to member at end i and from member to joint at end j, a push in +X gives: beams i < 0, j > 0;
        # columns i > 0, j < 0. Hence the same order at both ends: beams (+ Negative, - Positive), columns
        # (+ Positive, - Negative).
        pos_br, neg_br, lim_pos, lim_neg, yl_pos, yl_neg = ((pts_p, pts_n, u_p, u_n, y_p, y_n) if kind == 'column'
                                                            else (pts_n, pts_p, u_n, u_p, y_n, y_p))
        for end, (a, b_) in (('i', (fi, hi)), ('j', (hj, fj))):
            mat_fun = _hysteretic_sm if len(pts_p) > 3 else _hysteretic
            flex = mat_fun(m, pos_br, neg_br, pinch)
            shear = shear_material(a, b_, end) if end == 'i' else shear_material(b_, a, end)
            m.sec_tag += 1
            m.cmd('section', 'Aggregator', m.sec_tag, rigid, 'P', rigid, 'Vy', shear, 'Vz', flex, 'My',
                  rigid, 'Mz', rigid, 'T')
            orient = (0.0, 0.0, 1.0, 0.0, 1.0, 0.0) if kind == 'column' else (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
            tag = m.ele('zeroLengthSection', a, b_, m.sec_tag, '-orient', *orient)
            m.info['springs'].append({'type': 'flexure', 'member': label, 'end': end, 'ele': tag, 'dof_index': 3,
                                      'limit_pos': lim_pos, 'limit_neg': lim_neg,
                                      'yield': min(y_p, y_n), 'yield_pos': yl_pos, 'yield_neg': yl_neg})

    def hb(sub):
        return max([b.section_at(End.I).height for b in (sub.left_beam, sub.right_beam) if b is not None] or [0.0])

    # ---- columns ----
    for f in range(nf):
        for v in range(nv):
            sub_bot = factory.get_subassembly(frame.get_node_id(floor=f, vertical=v))
            sub_top = factory.get_subassembly(frame.get_node_id(floor=f + 1, vertical=v))
            lab = f'C{f + 1}-{v}'
            member(C[(f, v)], C[(f + 1, v)], (L[v], 0, H[f]), (L[v], 0, H[f + 1]),
                   0.5 * hb(sub_bot) if f > 0 else 0.0, 0.5 * hb(sub_top), sub_bot.above_column,
                   axial.get(lab, sub_top.axial), 'column', lab)
    # ---- beams ----
    for f in range(1, nf + 1):
        for j in range(nv - 1):
            sub_l = factory.get_subassembly(frame.get_node_id(floor=f, vertical=j))
            sub_r = factory.get_subassembly(frame.get_node_id(floor=f, vertical=j + 1))
            member(B[(f, j)], B[(f, j + 1)], (L[j], 0, H[f]), (L[j + 1], 0, H[f]),
                   0.5 * sub_l.below_column.section_at(End.J).height,
                   0.5 * sub_r.below_column.section_at(End.J).height, sub_l.right_beam, 0.0, 'beam', f'B{f}-{j}')
    # ---- joints (Pampanin scissors model) ----
    if not rigid_joints:
        for f in range(1, nf + 1):
            for v in range(nv):
                sub = factory.get_subassembly(frame.get_node_id(floor=f, vertical=v))
                n_ax = axial.get(f'C{f}-{v}', sub.axial)
                ecm = sub.joint_moment_capacity(n_ax)
                if sub.node_type in (NodeType.External, NodeType.TopExternal):
                    # first cracking of exterior joints at pt = 0.3 sqrt(fc) (0.2 with kj <= 0.2),
                    # NZSEE 2017 C5.5.3.1; Gentile 2017 Table 2.1
                    kj0 = sub.joint.tension_kj(sub.node_type)
                    joint_cr = dataclasses.replace(sub.joint, kj_external=min(kj0, 0.3), kj_top_external=min(kj0, 0.3)) \
                        if kj0 is not None and kj0 > 0.2 else sub.joint
                    ecm_cr = joint_cr.moment_capacity(sub, n_ax)
                else:
                    ecm_cr = 0.8 * ecm                # interior joints (Gentile 2017, Table 2.7)
                n_cols = (sub.above_column is not None) + 1
                l_face = (sub.column_length - 0.5 * hb(sub)) if sub.above_column is None \
                    else 0.5 * (sub.column_length - hb(sub))
                to_centre = n_cols * (sub.column_length / n_cols) / l_face
                mj, mcr = ecm * to_centre, min(ecm_cr, 0.9999 * ecm) * to_centre
                ry, ru = sub.joint.rotations(sub)
                rc = sub.joint.cracking_rotation
                if getattr(sub.joint, 'bilinear_backbone', False):
                    # joints.backbone = bilinear: elastic-perfectly plastic, secant to the yield rotation, as
                    # the SLaMA (classical hierarchy and SLaMA_stiffness)
                    mat = m.mat('MultiLinear', ry, _round_sig(mj), ru, _round_sig(mj * 1.0001),
                                1.5 * ru, _round_sig(RES_J * mj), 10 * ru, _round_sig(RES_J * mj * 1.0001))
                else:
                    mat = m.mat('MultiLinear', rc, _round_sig(mcr), ry, _round_sig(mj), ru, _round_sig(mj * 1.0001),
                                1.5 * ru, _round_sig(RES_J * mj), 10 * ru, _round_sig(RES_J * mj * 1.0001))
                m.cmd('equalDOF', C[(f, v)], B[(f, v)], 1, 2, 3, 4, 6)
                tag = m.ele('zeroLength', C[(f, v)], B[(f, v)], '-mat', mat, '-dir', 5)
                m.info['springs'].append({'type': 'joint', 'member': f'J{f}-{v}', 'ele': tag, 'dof_index': 0,
                                          'limit_pos': ru, 'limit_neg': ru, 'yield': ry, 'M': mj, 'N': n_ax})
    # ---- rigid diaphragms and masses ----
    masses = list(frame.masses)
    for f in range(1, nf + 1):
        xm = sum(L) / len(L)
        master = m.node(xm, 0.0, H[f], (0, 1, 1, 1, 1, 1))
        m.cmd('mass', master, _round_sig(masses[f - 1]), _round_sig(masses[f - 1]), 0.0, 0.0, 0.0, 0.0)
        m.cmd('rigidDiaphragm', 3, master, *[C[(f, v)] for v in range(nv)])
        m.info['floors'].append({'node': master, 'H': H[f], 'mass': masses[f - 1]})
    # ---- gravity ----
    m.cmd('timeSeries', 'Linear', 1)
    m.cmd('pattern', 'Plain', 1, 1, '{')
    for f in range(1, nf + 1):
        for v in range(nv):
            load = frame.loads[f * nv + v]
            if load:
                m.cmd('load', C[(f, v)], 0.0, 0.0, -_round_sig(load), 0.0, 0.0, 0.0)
    m.cmd('}')
    m.cmd('constraints', 'Penalty', 1.0e12, 1.0e12)
    m.cmd('numberer', 'RCM')
    m.cmd('system', 'UmfPack')
    m.cmd('test', 'EnergyIncr', 1.0e-10, 200)
    m.cmd('algorithm', 'Newton')
    m.cmd('integrator', 'LoadControl', 0.1)
    m.cmd('analysis', 'Static')
    m.cmd('analyze', 10)
    m.cmd('loadConst', '-time', 0.0)
    # ---- pushover pattern ----
    # 'linear': SLaMA distribution (mass x height); 'uniform': equal floor forces; 'mass': proportional to the
    # floor masses (Matteoni et al. 2023, Sec. 4.1: "force profile ... proportional to the buildings' masses")
    if force_profile == 'uniform':
        forces = [1.0 / nf] * nf
    elif force_profile == 'mass':
        forces = [mi / sum(masses) for mi in masses]
    else:
        forces = list(frame.floor_forces_distribution)
    m.cmd('timeSeries', 'Linear', 2)
    m.cmd('pattern', 'Plain', 2, 2, '{')
    for fl, fz in zip(m.info['floors'], forces):
        m.cmd('load', fl['node'], _round_sig(fz), 0.0, 0.0, 0.0, 0.0, 0.0)
    m.cmd('}')
    m.info.update({'roof': m.info['floors'][-1]['node'], 'target': target_drift * H[-1], 'n_steps': n_steps,
                   'Hn': H[-1], 'force_profile': force_profile})
    return m


# --------------------------------------------------------------------------------------------
# writers
# --------------------------------------------------------------------------------------------
def _fmt(x) -> str:
    return repr(x) if isinstance(x, str) else (f'{x:.9g}' if isinstance(x, float) else str(x))


def write_tcl(m: _Model, path: Path) -> None:
    out = ['# OpenSees 3D model exported from SLaMA (src/export/opensees.py)']
    for c in m.cmds:
        out.append('}' if c == ('}',) else ' '.join(str(a) if not isinstance(a, float) else f'{a:.9g}' for a in c))
    dU = m.info['target'] / m.info['n_steps']
    out += ['', '# pushover (displacement control at the roof master node)',
            f"recorder Node -file base_reactions.out -time -node {' '.join(map(str, m.info['base_nodes']))} -dof 1 reaction",
            f"recorder Node -file floor_disp.out -time -node {' '.join(str(fl['node']) for fl in m.info['floors'])} -dof 1 disp",
            f"integrator DisplacementControl {m.info['roof']} 1 {dU:.9g}",
            'analysis Static',
            f"for {{set i 0}} {{$i < {m.info['n_steps']}}} {{incr i}} {{",
            '  set ok [analyze 1]',
            '  if {$ok != 0} { algorithm KrylovNewton; set ok [analyze 1] }',
            '  if {$ok != 0} { algorithm NewtonLineSearch; set ok [analyze 1] }',
            '  if {$ok != 0} { algorithm Broyden 50; set ok [analyze 1] }',
            '  algorithm Newton',
            '  if {$ok != 0} { puts "analysis stopped at step $i"; break }',
            '}', 'wipe']
    path.write_text('\n'.join(out) + '\n')


def write_py(m: _Model, path: Path) -> None:
    out = ['"""OpenSeesPy 3D model exported from SLaMA (src/export/opensees.py).',
           'build() creates the model with gravity loads (reusable for static or dynamic analyses);',
           'pushover() runs the pushover. Run: python model.py"""',
           'import json', 'import openseespy.opensees as ops', '', 'def build():']
    for c in m.cmds:
        if c == ('}',):
            continue
        args = list(c)
        if args[-1] == '{':
            args = args[:-1]
        out.append('    ops.' + args[0] + '(' + ', '.join(_fmt(a) for a in args[1:]) + ')')
    out += ['', f'INFO = json.loads({json.dumps(m.info)!r})', '',
            'ALGS = (("KrylovNewton",), ("NewtonLineSearch",), ("Broyden", 50), ("BFGS",), ("ModifiedNewton", "-initial"))',
            '',
            'def _step(dU):',
            '    ok = ops.analyze(1)',
            '    for alg in ALGS:',
            '        if ok == 0: break',
            '        ops.algorithm(*alg); ok = ops.analyze(1)',
            '    if ok != 0:   # subdivide the step',
            '        ops.algorithm("Newton"); ops.integrator("DisplacementControl", INFO["roof"], 1, dU / 50)',
            '        for _ in range(50):',
            '            ok = ops.analyze(1)',
            '            for alg in ALGS[:2]:',
            '                if ok == 0: break',
            '                ops.algorithm(*alg); ok = ops.analyze(1)',
            '            if ok != 0: break',
            '        ops.integrator("DisplacementControl", INFO["roof"], 1, dU)',
            '    ops.algorithm("Newton")',
            '    return ok',
            '',
            'def _el_shear(tag):',
            '    f = ops.eleResponse(tag, "localForce")',
            '    return f[2]',
            '',
            'def pushover(out_file="pushover_results.json", stop_ratio=0.8):',
            '    build()',
            '    dU = INFO["target"] / INFO["n_steps"]',
            '    ops.integrator("DisplacementControl", INFO["roof"], 1, dU)',
            '    ops.analysis("Static")',
            '    res = {"V": [], "disp": [], "springs": [], "col_axial": [], "shear": []}',
            '    res["col_axial0"] = [ops.eleResponse(c["ele"], "localForce")[0] for c in INFO["columns"]]',
            '    vmax = 0.0',
            '    for i in range(INFO["n_steps"]):',
            '        if _step(dU) != 0:',
            '            print("analysis stopped at step", i); break',
            '        if max(abs(ops.nodeDisp(fl["node"], 1)) for fl in INFO["floors"]) > 2.0 * INFO["target"]:',
            '            print("diverged at step", i); break   # spurious converged step',
            '        ops.reactions()',
            '        v = -sum(ops.nodeReaction(n, 1) for n in INFO["base_nodes"])',
            '        res["V"].append(v)',
            '        res["disp"].append([ops.nodeDisp(fl["node"], 1) for fl in INFO["floors"]])',
            '        res["springs"].append([ops.eleResponse(s["ele"], "deformation")[s["dof_index"]] for s in INFO["springs"]])',
            '        res["col_axial"].append([ops.eleResponse(c["ele"], "localForce")[0] for c in INFO["columns"]])',
            '        res["shear"].append([_el_shear(s["ele"]) for s in INFO["shear"]])',
            '        vmax = max(vmax, v)',
            '        if vmax > 0 and v < stop_ratio * vmax: break',
            '    res["info"] = INFO',
            '    json.dump(res, open(out_file, "w"))',
            '    return res', '', '',
            'if __name__ == "__main__":', '    pushover()']
    path.write_text('\n'.join(out) + '\n')


def export(frame, factory, out_dir: Path, direction: Direction = Direction.Positive, force_profile: str = 'linear',
           target_drift: float = 0.05, n_steps: int = 500, axial: Dict[str, float] | str | None = 'slama',
           shear_model: str = 'limitstate', p_delta: bool = True, stiffness: str = 'secant') -> Path:
    """Writes model.tcl and model.py in out_dir. axial: 'slama' | 'gravity' | dict. Returns model.py."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if axial == 'slama':
        axial = slama_axial_loads(frame, factory, direction)
    elif axial == 'gravity':
        axial = None
    m = build_model(frame, factory, direction, force_profile, target_drift, n_steps, axial, shear_model, p_delta,
                    stiffness)
    write_tcl(m, out_dir / 'model.tcl')
    write_py(m, out_dir / 'model.py')
    return out_dir / 'model.py'


def run_py(model_py: Path, timeout: int = 3600) -> dict:
    """Runs the exported OpenSeesPy model (pushover) in its folder and returns the raw results."""
    model_py = Path(model_py)
    p = subprocess.run([sys.executable, model_py.name], cwd=model_py.parent, capture_output=True, text=True,
                       timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-2000:])
    return json.loads((model_py.parent / 'pushover_results.json').read_text())


def ultimate_axial_loads(res: dict, step: int) -> Dict[str, float]:
    """Column axial loads (compression positive, kN) at the given pushover step."""
    out = {}
    for c, lf0, lf in zip(res['info']['columns'], res['col_axial0'], res['col_axial'][step]):
        sign = (1.0 if c['N0'] * lf0 >= 0 else -1.0) if abs(lf0) > 1e-9 else -1.0
        out[c['label']] = sign * lf
    return out


def run(frame, factory, out_dir: Path, direction: Direction = Direction.Positive, force_profile: str = 'linear',
        target_drift: float = 0.05, n_steps: int = 500, axial: str = 'slama', shear_model: str = 'limitstate',
        p_delta: bool = True, stiffness: str = 'secant') -> dict:
    """
    Exports and runs the pushover. axial: 'slama' (default), 'gravity' or 'iteration' (gravity run,
    then a second run with the axial loads at the ultimate point of the first).
    """
    first = 'gravity' if axial == 'iteration' else axial
    py = export(frame, factory, out_dir, direction, force_profile, target_drift, n_steps, first, shear_model, p_delta, stiffness)
    pp = postprocess(run_py(py))
    if axial == 'iteration':
        res = json.loads((Path(out_dir) / 'pushover_results.json').read_text())
        ax = ultimate_axial_loads(res, pp['ultimate_step'])
        py = export(frame, factory, out_dir, direction, force_profile, target_drift, n_steps, ax, shear_model, p_delta, stiffness)
        pp = postprocess(run_py(py))
    return pp


# --------------------------------------------------------------------------------------------
# post-processing
# --------------------------------------------------------------------------------------------
def postprocess(res: dict) -> dict:
    """
    - ultimate point (consistent with SLaMA): first flexural hinge at theta_u, first joint at its
      ultimate drift or first shear failure (element shear reaching the SLaMA shear envelope);
    - collapse point: 80% of the peak base shear on the descending branch (or last step);
    - bilinear up to the ultimate point: secant stiffness to the first yielding + equal areas
      (Gentile 2017, Sec. 3.4); displacements at the effective height (Priestley et al. 2007, Eq. 8).
    """
    info = res['info']
    m = [fl['mass'] for fl in info['floors']]
    Hs = [fl['H'] for fl in info['floors']]
    # drop the steps after a divergence: roof displacement going backwards or jumping beyond the target
    keep = len(res['V'])
    target = info.get('target', float('inf'))
    for k in range(1, len(res['V'])):
        r0, r1 = res['disp'][k - 1][-1], res['disp'][k][-1]
        floors_back = any(b < a - 0.02 * max(abs(a), 1e-3) for a, b in zip(res['disp'][k - 1], res['disp'][k]))
        if (r1 < r0 - 1e-9 or abs(r1) > 1.5 * target or not math.isfinite(res['V'][k]) or floors_back
                or res['V'][k] < 0 < res['V'][k - 1]):
            keep = k
            break
    res = {**res, **{key: res[key][:keep] for key in ('V', 'disp', 'springs', 'shear', 'col_axial') if key in res}}
    V = res['V']
    n = len(V)

    def heff(disp):
        num = sum(mi * d * d for mi, d in zip(m, disp))
        den = sum(mi * d for mi, d in zip(m, disp))
        return (num / den if den else 0.0), (sum(mi * d * hh for mi, d, hh in zip(m, disp, Hs)) / den if den else 0.0)

    d_eff = [heff(d)[0] for d in res['disp']]
    roof = [d[-1] for d in res['disp']]
    flex = {(s['member'], s.get('end')): k for k, s in enumerate(info['springs']) if s['type'] == 'flexure'}
    first_yield = first_ult = None
    ult_what = None
    for k in range(n):
        for s, val in zip(info['springs'], res['springs'][k]):
            # yield of the branch the spring is on (sign-aware)
            yl = s.get('yield_pos' if val >= 0 else 'yield_neg', s['yield'])
            if first_yield is None and abs(val) >= yl * 1.05:
                first_yield = k
            lim = s['limit_pos'] if val >= 0 else s['limit_neg']
            if first_ult is None and abs(val) >= lim:
                first_ult, ult_what = k, {'type': s['type'], 'member': s['member'], 'end': s.get('end')}
        for sh, vel in zip(info['shear'], res['shear'][k]):
            ki = flex.get((sh['member'], 'i'))
            rot = abs(res['springs'][k][ki]) - sh.get('t1', 0.0) + sh['theta_y'] if ki is not None else sh['theta_y']
            if rot <= sh['th1']:
                vlim = sh['V0']
            elif rot >= sh['th2']:
                vlim = sh['Vr']
            else:
                vlim = sh['V0'] + (sh['Vr'] - sh['V0']) * (rot - sh['th1']) / (sh['th2'] - sh['th1'])
            if first_ult is None and abs(vel) >= 0.98 * vlim:
                first_ult, ult_what = k, {'type': 'shear', 'member': sh['member']}
        if first_ult is not None:
            break
    stopped = first_ult is None
    if first_ult is None:
        first_ult = n - 1
    if first_yield is None:
        first_yield = first_ult
    k_peak = max(range(n), key=lambda i: V[i])
    collapse = next((i for i in range(k_peak, n) if V[i] <= 0.8 * V[k_peak]), n - 1)

    def bilinear(k_end):
        k_sec = V[first_yield] / d_eff[first_yield] if d_eff[first_yield] else 0.0
        area = sum(0.5 * (V[i] + V[i - 1]) * (d_eff[i] - d_eff[i - 1]) for i in range(1, k_end + 1))
        du = d_eff[k_end]
        a, b_, c = (1.0 / (2.0 * k_sec) if k_sec else 0.0), -du, area
        Vb = (-b_ - math.sqrt(b_ * b_ - 4 * a * c)) / (2 * a) if a > 0 and b_ * b_ - 4 * a * c >= 0 else V[k_end]
        Vb = min(Vb, max(V[:k_end + 1]))
        return {'V': Vb, 'dy': Vb / k_sec if k_sec else 0.0, 'du': du}

    return {'V': V, 'd_eff': d_eff, 'roof': roof, 'H_eff': heff(res['disp'][first_ult])[1],
            'first_yield_step': first_yield, 'ultimate_step': first_ult, 'ultimate_spring': ult_what,
            'analysis_stopped_before_ultimate': stopped, 'peak_step': k_peak, 'collapse_step': collapse,
            'bilinear': bilinear(first_ult), 'bilinear_collapse': bilinear(collapse)}


def plot_comparison(slama_cap, pp: dict, path: Path, refs: list | None = None, title: str = '') -> None:
    """Capacity curves at the effective height: SLaMA, OpenSees pushover (curve, bilinear, ultimate and
    80% points) and references [{'label', 'pts': [(d_cm, V), ...], 'style': 'slama'|'po'|'other'}]."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8.5, 5.2), constrained_layout=True)
    fig.patch.set_facecolor('#fcfcfb'); ax.set_facecolor('#fcfcfb')
    styles = {'slama': dict(color='#8a8984', lw=1.8, ls='--'), 'po': dict(color='#52514e', lw=1.8),
              'other': dict(color='#b9b8b2', lw=1.4, ls=':')}
    for r in refs or []:
        xs, ys = zip(*r['pts'])
        ax.plot(xs, ys, label=r['label'], **styles.get(r.get('style'), styles['po']))
    ax.plot([100 * d for d in pp['d_eff']], pp['V'], color='#eb6834', lw=1.3, alpha=0.7, label='OpenSees pushover')
    b = pp['bilinear']
    ax.plot([0, 100 * b['dy'], 100 * b['du']], [0, b['V'], b['V']], color='#eb6834', lw=2.4,
            label='OpenSees bilineare (fino al 1° elemento a rottura)')
    k, kc = pp['ultimate_step'], pp['collapse_step']
    ax.plot(100 * pp['d_eff'][k], pp['V'][k], 'o', color='#d03b3b', ms=7, label='OpenSees: 1° elemento a rottura')
    ax.plot(100 * pp['d_eff'][kc], pp['V'][kc], 'v', color='#52514e', ms=7, label='OpenSees: 80% del picco')
    xs = [100 * d for d in slama_cap.disp]
    ys = list(slama_cap.base_shear)
    if xs and xs[0] > 0:
        xs, ys = [0.0] + xs, [0.0] + ys
    ax.plot(xs, ys, color='#2a78d6', lw=2.4, label='SLaMA')
    ax.set_xlabel("spostamento all'altezza efficace [cm]"); ax.set_ylabel('taglio alla base V [kN]')
    ax.set_xlim(left=0); ax.set_ylim(bottom=0)
    ax.grid(True, color='#e4e3df', lw=0.6)
    for sp in ('top', 'right'):
        ax.spines[sp].set_visible(False)
    ax.legend(frameon=False, fontsize=7.5, loc='lower right')
    ax.set_title(title, loc='left', fontsize=11)
    fig.savefig(path, dpi=140)
    plt.close(fig)
