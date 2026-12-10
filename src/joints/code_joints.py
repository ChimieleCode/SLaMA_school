"""
Joint models selectable with `joints.model`: rigid joints and the NZSEE 2017 joints with and without
shear reinforcement.

- `RigidJoint`: joints designed with capacity design (High-Code); they never govern the hierarchy
  (NTC 2018 7.4.4.3: no check for fully confined joints).
- `NZSEEJoint`: principal-stress joint of NZSEE 2017 C5.5.3.1 (Eqs. C5.37-C5.40). Without stirrups
  (Low/Pre-Code) the horizontal joint shear is 0.85 kj sqrt(fc) sqrt(1 + fv / (kj sqrt(fc))) bj hc;
  with stirrups (Moderate-Code) 0.85 kj sqrt(fc) sqrt(1 + (fv + fh) / (kj sqrt(fc)) + fv fh /
  (kj sqrt(fc))^2) bj hc, fh = Ash fyh / (bj hb). kj: 0.8 for interior joints, and for exterior joints
  0.4 (deformed bars bent into the joint), 0.3 (deformed bars bent away from the joint) or 0.2 (plain
  round bars with end hooks). Interior joints are also limited by the principal compression
  (compression_kj fc).

  The exterior values are those of the experimental degradation curves collected by Pampanin, Calvi &
  Moratti (2002, ECEE paper 726, Fig. 8): tee joints with deformed bars bent in reach pt = 0.42 sqrt(fc)
  (Priestley 1997); with bars bent away failure starts at 0.29 sqrt(fc) and cannot harden further;
  with smooth bars and end hooks first diagonal cracking occurs at 0.19-0.20 sqrt(fc), followed by a
  sudden strength drop. The top joints (tee and knee joints of the roof) keep the coefficients of the
  original model (`analysis.joints.tension_kj`, 0.42: peak of Priestley's 1997 curve for tee and knee
  joints with deformed bars, Pampanin et al. 2002 Fig. 8).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.elements.protocols import End
from src.enums import NodeType
from src.joints.principal_stress import INTERNAL_NODES, PrincipalStressJoint, effective_joint_width

if TYPE_CHECKING:
    from src.subassembly.subassembly import Subassembly

# NZSEE 2017 C5.5.3.1, values of kj
KJ_INTERIOR = 0.8
KJ_EXTERIOR = {'bent_in': 0.4, 'bent_away': 0.3, 'plain_hooked': 0.2}


@dataclass(frozen=True)
class RigidJoint:
    """
    Joint that never governs the hierarchy (infinite capacity), High-Code joints

    Args:
        internal_rotations, external_rotations: yielding and ultimate rotations [rad] (not used by the
            hierarchy, kept for the subassembly interface).
        cracking_rotation: rotation at joint cracking [rad].
    """
    internal_rotations: tuple[float, float]
    external_rotations: tuple[float, float]
    cracking_rotation: float
    allow_unequal_beams: bool = False
    bilinear_backbone: bool = False
    panel_rotations: bool = False

    def tension_kj(self, node_type: NodeType) -> float | None:
        """Returns None: a rigid joint has no principal-tension coefficient."""
        return None

    def moment_capacity(self, sub: Subassembly, axial: float) -> float:
        """Infinite capacity: the joint never governs."""
        return math.inf

    def rotations(self, sub: Subassembly) -> tuple[float, float]:
        """Yielding and ultimate rotations [rad] for the node type."""
        if sub.node_type in INTERNAL_NODES:
            return self.internal_rotations
        return self.external_rotations


@dataclass(frozen=True)
class NZSEEJoint(PrincipalStressJoint):
    """
    Principal-stress joint of NZSEE 2017 with optional joint stirrups (see the module docstring)

    Args (beyond those of `PrincipalStressJoint`):
        ash: total area of the horizontal joint stirrups in the direction of the shear [m2], 0 without
        fyh: yield strength of the joint stirrups [kPa]; 0 uses the steel of the column section
    """
    ash: float = 0.0
    fyh: float = 0.0

    def moment_capacity(self, sub: Subassembly, axial: float) -> float:
        """
        Joint capacity as column-equivalent moment [kNm]: the lowest of the principal tension and, for
        interior joints (top floor included), the principal compression; 0 if the axial load exceeds them.
        """
        assert sub.below_column is not None
        kj = self.tension_kj(sub.node_type)
        assert kj is not None
        col = sub.below_column.section_at(End.J)
        area = effective_joint_width(sub) * col.height      # bj hc, NZS 3101:2006 15.3.4
        pt = kj * math.sqrt(col.concrete.fc * 1e-3) * 1e3   # kPa
        fv = axial / area
        beam_height = max(
            sub.right_beam.section_at(End.I).height if sub.right_beam is not None else 0.0,
            sub.left_beam.section_at(End.J).height if sub.left_beam is not None else 0.0
        )
        fyh = self.fyh if self.fyh > 0 else col.steel.fy        # default: steel of the frame
        fh = self.ash * fyh / (effective_joint_width(sub) * beam_height) if self.ash > 0 else 0.0
        radicand = 1.0 + (fv + fh) / pt + fv * fh / pt ** 2
        if radicand <= 0:
            return 0.0
        conversion = self._conversion_factor(sub)
        tension = 0.85 * area * pt * math.sqrt(radicand) * conversion
        if sub.node_type in INTERNAL_NODES:
            pc = self.compression_kj * col.concrete.fc
            if 1.0 - fv / pc <= 0:
                return 0.0
            compression = 0.85 * area * pc * math.sqrt(1.0 - fv / pc) * conversion
            return min(tension, compression)
        return tension
