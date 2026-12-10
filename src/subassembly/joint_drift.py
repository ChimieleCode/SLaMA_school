"""
Subassembly drift of a joint-governed subassembly (option `joints.rotation_reference`).

Pampanin, Magenes & Carr (2003), "Modelling of shear hinge mechanism in poorly detailed RC beam-column
joints", fib Symposium, Athens: the joint rotations of the shear-hinge model are joint shear deformations of
the panel (Sec. 4: "joint spring rotation corresponds to the joint shear deformation"); the interstorey
(subassembly) drift is the sum of the contributions of joint, columns and beams (Eqs. 1-2,
theta_tot = theta_joint + theta_column + theta_beam); Fig. 16 pairs them for exterior tee-joints
(gamma 0.0002 / 0.005 / 0.01 / 0.015 rad with subassembly drift 0.65 / 1.0 / 1.5 / 2.0 %).

With `rotation_reference = panel` the yield and ultimate rotations of the joint model are read as gamma and
the subassembly drift adds the elastic rotation of beams and columns when the joint carries its capacity:
theta_el = M_node * (1 / sum K_beams + 1 / sum K_columns), M_node = n_columns * M_joint (column-equivalent),
element stiffness = yield moment / yield rotation, as in the subassembly stiffness of Matteoni et al. (2023,
Eq. 1). Beams and columns stay elastic because the joint is the weakest element. Default `drift` reads the
rotations as subassembly drift, as in the original implementation.
"""
from src.elements.protocols import End
from src.enums import Direction
from src.subassembly.common import flip_direction


def _secant(mr) -> float:
    return mr.mom_y / mr.rot_y


def members_elastic_rotation(sub, direction: Direction = Direction.Positive) -> float:
    """Elastic rotation of beams and columns of the subassembly when the joint carries its capacity [rad]"""
    counter = flip_direction(direction)
    k_beams = 0.0
    if sub.left_beam is not None:
        k_beams += _secant(sub.left_beam.moment_rotation(End.J, counter))
    if sub.right_beam is not None:
        k_beams += _secant(sub.right_beam.moment_rotation(End.I, direction))
    assert sub.below_column is not None    # base nodes have no joint
    k_cols = _secant(sub.below_column.moment_rotation(End.J, counter, axial=sub.axial))
    n_cols = 1
    if sub.above_column is not None:
        k_cols += _secant(sub.above_column.moment_rotation(End.I, direction, axial=sub.axial))
        n_cols += 1
    m_node = n_cols * sub.joint_moment_capacity(sub.axial)
    return m_node * (1.0 / k_beams + 1.0 / k_cols)


def joint_subassembly_rotations(sub, direction: Direction = Direction.Positive) -> tuple[float, float]:
    """Yield and ultimate subassembly drift [rad] of a joint-governed subassembly"""
    rot_y, rot_c = sub.joint.rotations(sub)
    if getattr(sub.joint, 'panel_rotations', False):
        el = members_elastic_rotation(sub, direction)
        return rot_y + el, rot_c + el
    return rot_y, rot_c
