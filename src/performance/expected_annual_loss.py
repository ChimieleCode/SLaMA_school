"""
Expected annual loss (PAM) of a building from its IS-D and IS-V.

`compute_PAM` integrates the annual frequencies of the SLO, SLD, SLV and SLC limit states against the
loss ratios of the same states (trapezoidal rule) and returns the frequencies [1/year], the loss
ratios [-] and the PAM as a fraction of the reconstruction cost.

Changes from Michele's original implementation (commit 1a29efe):
- The trapezoidal sum is a numpy expression instead of a Python generator; same values up to
  float rounding. The result is a plain `float`.
- `FrameCapacity` is imported from `src.capacity.results`; `hazard` is typed
  `Sequence[SeismicHazard]` and the return `dict` (was `dict()`); units documented.
"""
from collections.abc import Sequence

import numpy as np

from src.capacity.results import FrameCapacity
from src.hazard import SeismicHazard
from src.performance.capacity_demand import compute_ISD, compute_ISV


def compute_PAM(capacity: FrameCapacity, hazard: Sequence[SeismicHazard]) -> dict:
    """
    Computes the PAM according to NTC2018

    The annual frequencies of the SLO, SLD, SLV and SLC limit states are integrated against
    the loss ratios of the same states (trapezoidal rule).

    Args:
        capacity (FrameCapacity): two-point capacity curve [m, kN] with its effective mass [t]
        hazard (Sequence[SeismicHazard]): spectra of the limit states, SLD first and SLV last

    Returns:
        dict: 'frequencies' (annual frequency of each loss ratio point [1/year]), 'loss_ratios'
        (cost of repair over reconstruction cost [-]) and 'PAM' (average annual loss, as a
        fraction of the reconstruction cost: multiply by 100 for `get_PAM_risk_class`)
    """
    loss_ratios = (0., 0.07, 0.15, 0.5, 0.8, 1.)
    frequencies = (0.1,)
    SLD_freq = (50 * compute_ISD(capacity, hazard[0])**(1/0.41))**-1
    SLV_freq = (475 * compute_ISV(capacity, hazard[-1])**(1/0.41))**-1
    SLO_freq = 1.67 * SLD_freq
    SLC_freq = 0.49 * SLV_freq
    frequencies += (
        min(frequencies[0], SLO_freq),
        min(frequencies[0], SLD_freq),
        SLV_freq,
        SLC_freq,
        SLC_freq
    )
    freq = np.asarray(frequencies)
    loss = np.asarray(loss_ratios)
    expected_annual_loss = float(
        np.sum((freq[:4] - freq[1:5]) * (loss[1:5] + loss[:4]) * 0.5)
        + freq[-1] * loss[-1]
    )
    return {
        'frequencies' : frequencies,
        'loss_ratios' : loss_ratios,
        'PAM' : expected_annual_loss
    }
