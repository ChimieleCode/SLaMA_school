"""
Result values of the section strategies.

`MomentCurvature` (yield and capacity moment [kNm] and curvature [1/m]), `ShearEnvelope` (shear capacities
[kN] with the ductilities bounding their degradation) and `MNDomain` (vertices of the M-N domain).

Changes from Michele's original implementation (commit 1a29efe):
- Moved from src/sections/__init__.py, next to the `Section` ABC.
- The dataclasses are now frozen and hashable so they can be cached and shared; the inline comments on
  the fields became docstrings with units.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class MomentCurvature:
    """
    Yielding and capacity points of the moment-curvature response

    Attributes:
        mom_y: yielding moment [kNm]
        mom_c: capacity moment [kNm]
        phi_y: yielding curvature [1/m]
        phi_c: capacity curvature [1/m]
    """
    mom_y: float
    mom_c: float
    phi_y: float
    phi_c: float


@dataclass(frozen=True)
class ShearEnvelope:
    """
    Shear capacity degrading with displacement ductility

    Attributes:
        cap_undamaged: shear capacity before degradation [kN]
        cap_residual: residual shear capacity [kN]
        duc_undamaged: displacement ductility where degradation starts [-]
        duc_residual: displacement ductility where the residual capacity is reached [-]
    """
    cap_undamaged: float
    cap_residual: float
    duc_undamaged: float
    duc_residual: float
    # Intermediate (ductility, shear [kN]) points between the undamaged and the residual ones, for codes whose degradation is not a single line (NTC 2018 Circolare C8.7.2.3.5),
    # and the kind of ductility: 'curvature' (theta = theta_y + (mu - 1) Lp phi_y, NZSEE 2017) or
    # 'rotation' (theta = mu theta_y, NTC 2018 Circolare and ASCE 41).
    points: tuple[tuple[float, float], ...] = ()
    ductility: str = 'curvature'

    def polyline(self) -> list[tuple[float, float]]:
        """(ductility, shear) points from the undamaged to the residual capacity"""
        return [(self.duc_undamaged, self.cap_undamaged), *self.points, (self.duc_residual, self.cap_residual)]


@dataclass(frozen=True)
class MNDomain:
    """
    Vertices of the moment-axial load interaction domain, ordered by increasing axial load

    Attributes:
        moment: bending moments [kNm]
        axial: axial loads [kN], negative in tension
    """
    moment: list[float]
    axial: list[float]
