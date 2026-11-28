"""
Capacity-demand comparison of a capacity curve against the seismic hazard (IS-V, IS-D).

`compute_ISV` and `compute_ISD` return the ratio [-] between the capacity acceleration and the
spectral acceleration at the effective period; `get_damping` gives the equivalent viscous damping
ratio [-] from the displacement ductility (NZSEE C2 table). Masses in t, displacements in m, forces in kN.

Changes from Michele's original implementation (commit 1a29efe):
- `get_damping` uses `np.interp` over the module-level tables instead of building a scipy `interp1d`
  per call and calling its private `_evaluate`; the `scipy` import is gone. Same values.
- `FrameCapacity` is imported from `src.capacity.results` (was `model.data_models`).
- The spectral acceleration is stored before the division; arguments and units documented.
- `compute_ISD` still reads the first curve point, so it needs the two-point curves of the
  yielding and damaged mechanisms, as at 1a29efe.
"""
import math

import numpy as np

from src.capacity.results import FrameCapacity
from src.hazard import SeismicHazard

# gravity acceleration [m/s²]
G = 9.81

# NZSEE C2 table: ductility -> viscous damping added to the 5% of the elastic response [%]
_DUCTILITY_VALUES = (1, 1.25, 2, 3, 6)
_ADDED_DAMPING_VALUES = (0, 2, 6, 8, 10)


def compute_ISV(capacity: FrameCapacity, hazard: SeismicHazard) -> float:
    """
    Compute the IS-V (analog of %NBS) for a given capacity curve and seismic demand

    The last point of the curve gives the capacity; the damping follows its ductility.

    Args:
        capacity (FrameCapacity): capacity curve [m, kN] with its effective mass [t]
        hazard (SeismicHazard): life-safety (SLV) spectrum

    Returns:
        float: ratio between the capacity acceleration and the spectral acceleration at the effective period [-]
    """
    acc_capacity = capacity.base_shear[-1] / capacity.mass / G
    effective_period = math.sqrt(capacity.disp[-1] / acc_capacity * 4 * math.pi**2 / G)
    damping = get_damping(capacity.disp[-1] / capacity.disp[0])
    spectral_acc = hazard.get_spectral_acceleration(effective_period, damping)
    return acc_capacity / spectral_acc


def compute_ISD(capacity: FrameCapacity, hazard: SeismicHazard) -> float:
    """
    Compute the IS-D (analog of %NBS at damage state) for a given capacity curve and seismic demand

    The first point of the curve gives the capacity, so it must be the yielding point
    (two-point curves, as the damaged and yielding mechanisms produce).

    Args:
        capacity (FrameCapacity): capacity curve [m, kN] with its effective mass [t]
        hazard (SeismicHazard): damage-limit (SLD) spectrum

    Returns:
        float: ratio between the capacity acceleration and the spectral acceleration at the effective period [-]
    """
    acc_capacity = capacity.base_shear[0] / capacity.mass / G
    effective_period = math.sqrt(capacity.disp[0] / acc_capacity * 4 * math.pi**2 / G)
    spectral_acc = hazard.get_spectral_acceleration(effective_period)
    return acc_capacity / spectral_acc


def get_damping(ductility: float) -> float:
    """
    Computes damping according to C2 NZSEE

    Args:
        ductility (float): displacement ductility [-]

    Returns:
        float: equivalent viscous damping ratio [-]: 5% up to ductility 1, increasing linearly
        to 15% at ductility 6 and beyond
    """
    base_damping = 0.05
    return base_damping + 0.01 * float(np.interp(ductility, _DUCTILITY_VALUES, _ADDED_DAMPING_VALUES))
