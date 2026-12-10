"""
Beam-column joint governed by principal stresses.

`PrincipalStressJoint` is a frozen dataclass giving the joint capacity as a column-equivalent moment [kNm]:
the lowest of the principal tension limit and (internal nodes) the principal compression limit, for the
axial load [kN] on the column. Concrete strengths are in kPa; the shear-to-moment conversion factor is
cached on the geometry values.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `Subassembly.domain_MN` and `Subassembly._shear_moment_conversion_factor` in
  src/subassembly.py.
- The coefficients (`kj_*`, `compression_kj`) and node rotations are injected fields instead of `cfg`
  read at import time; the per-node `kj` is looked up with `tension_kj(node_type)`.
- The conversion factor is a module-level `@cache` function keyed on the geometry values (was
  `@cache` on a method, keyed on the subassembly identity).
- Beam and column dimensions are read through `section_at(End...)` with `height`/`depth`/`width`
  properties; the formulas are unchanged.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from src.elements.protocols import End
from src.enums import NodeType

if TYPE_CHECKING:
    from src.subassembly.subassembly import Subassembly

INTERNAL_NODES = (
    NodeType.Internal,
    NodeType.TopInternal
)
TOP_NODES = (
    NodeType.TopExternal,
    NodeType.TopInternal
)


@cache
def _shear_moment_conversion_factor(node_type: NodeType,
                                    beam_length: float,
                                    column_length: float,
                                    beam_height: float,
                                    beam_depth: float,
                                    below_column_height: float) -> float:
    """
    Returns the factor that converts the joint shear capacity [kN] into an
    equivalent column moment [kNm].

    Args:
        node_type: position of the node in the frame.
        beam_length: sum of the half spans of the beams at the node [m].
        column_length: sum of the half storeys of the columns at the node [m].
        beam_height: height of the deepest beam [m].
        beam_depth: depth of the shallowest beam [m].
        below_column_height: height of the column section below [m].
    """
    if node_type in INTERNAL_NODES:
        beam_factor = beam_length - below_column_height
    else:
        beam_factor = beam_length - 0.5 * below_column_height
    if node_type in TOP_NODES:
        column_factor = column_length - 0.5 * beam_height
    else:
        column_factor = 0.5 * (column_length - beam_height)

    return (
        (0.9 * column_factor * beam_length * beam_depth)
        / (column_length * beam_factor - 0.9 * beam_length * beam_depth)
    )


def effective_joint_width(sub: Subassembly) -> float:
    """
    Effective joint width bj [m] (NZS 3101:2006 15.3.4; NZSEE 2017 C5, Eqs. C5I.11-C5I.12): with column width
    bc and beam width bw (the wider beam at the node), bj = min(bc, bw + 0.5 hc) if bc >= bw, otherwise
    bj = min(bw, bc + 0.5 hc).
    """
    assert sub.below_column is not None
    col = sub.below_column.section_at(End.J)
    bc, hc = col.width, col.height
    widths = [b.section_at(e).width for b, e in ((sub.right_beam, End.I), (sub.left_beam, End.J)) if b is not None]
    if not widths:
        return bc
    bw = max(widths)
    return min(bc, bw + 0.5 * hc) if bc >= bw else min(bw, bc + 0.5 * hc)


@dataclass(frozen=True)
class PrincipalStressJoint:
    """
    Beam-column joint governed by principal tensile (and compressive) stresses.

    Args:
        kj_internal, kj_external, kj_top_internal, kj_top_external: principal tension
            coefficient (times sqrt(fc in MPa)) per node type.
        compression_kj: principal compression coefficient of internal nodes.
        internal_rotations, external_rotations: yielding and ultimate rotations [rad].
        cracking_rotation: rotation at joint cracking [rad].
    """
    kj_internal: float
    kj_external: float
    kj_top_internal: float
    kj_top_external: float
    compression_kj: float
    internal_rotations: tuple[float, float]
    external_rotations: tuple[float, float]
    cracking_rotation: float
    # accept interior nodes with beams of different depth (joints.unequal_beam_depths)
    allow_unequal_beams: bool = False
    # elastic-perfectly plastic backbone, secant to the yield rotation (joints.backbone)
    bilinear_backbone: bool = False
    # rotations are panel shear deformations (joints.rotation_reference = panel)
    panel_rotations: bool = False

    def tension_kj(self, node_type: NodeType) -> float | None:
        """Returns the principal tension coefficient of a node type, None for Base."""
        return {
            NodeType.Internal: self.kj_internal,
            NodeType.External: self.kj_external,
            NodeType.TopInternal: self.kj_top_internal,
            NodeType.TopExternal: self.kj_top_external
        }.get(node_type)

    def _conversion_factor(self, sub: Subassembly) -> float:
        """Conversion factor from joint shear capacity to column-equivalent moment."""
        beam_height = max(
            sub.right_beam.section_at(End.I).height
                if sub.right_beam is not None else 0,
            sub.left_beam.section_at(End.J).height
                if sub.left_beam is not None else 0
        )
        beam_depth = min(
            sub.right_beam.section_at(End.I).depth
                if sub.right_beam is not None else 1e3,
            sub.left_beam.section_at(End.J).depth
                if sub.left_beam is not None else 1e3
        )
        # joints of the base are modelled by ColumnBaseJoint; every other node has a column below
        assert sub.below_column is not None
        return _shear_moment_conversion_factor(
            sub.node_type,
            sub.beam_length,
            sub.column_length,
            beam_height,
            beam_depth,
            sub.below_column.section_at(End.J).height
        )

    def moment_capacity(self, sub: Subassembly, axial: float) -> float:
        """
        Returns the joint capacity as column-equivalent moment [kNm], the lowest of the
        tension and (internal nodes) compression limits; 0 if the axial load exceeds them.

        Args:
            sub: subassembly of the joint.
            axial: axial load on the column [kN].
        """
        # joints of the base are modelled by ColumnBaseJoint; every other node has a column below
        assert sub.below_column is not None
        kj = self.tension_kj(sub.node_type)
        # every node type except Base has a coefficient, and Base uses ColumnBaseJoint
        assert kj is not None
        node_area = effective_joint_width(sub) * sub.below_column.section_at(End.J).height
        tensile_strength_MPa = kj * math.sqrt(
            sub.below_column.section_at(End.J).concrete.fc * 10**-3
        )

        try:
            tension_capacity = (
                0.85 * node_area
                * tensile_strength_MPa * 10**3
                * math.sqrt(1 + axial * 10**-3 / (node_area * tensile_strength_MPa))
                * self._conversion_factor(sub)
            )
        except ValueError:
            return 0

        if sub.node_type == NodeType.Internal:
            compression_strength_MPa = (
                self.compression_kj
                * sub.below_column.section_at(End.J).concrete.fc
                * 10**-3
            )
            try:
                compression_capacity = (
                    0.85 * node_area
                    * compression_strength_MPa * 10**3
                    * math.sqrt(1 - axial * 10**-3 / (node_area * compression_strength_MPa))
                    * self._conversion_factor(sub)
                )
                return min(compression_capacity, tension_capacity)
            except ValueError:
                return 0

        return tension_capacity

    def rotations(self, sub: Subassembly) -> tuple[float, float]:
        """Returns the yielding and ultimate rotations [rad] for the node type."""
        if sub.node_type in INTERNAL_NODES:
            return self.internal_rotations
        return self.external_rotations
