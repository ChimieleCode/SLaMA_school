"""
Plots of capacity curves and of their comparison with the seismic demand (ADRS).

`plot_base_shear` draws base shear [kN] against displacement [m]; `plot_ADRS` draws the capacity in
the acceleration-displacement plane [g, m] with the SLV (and SLD) spectra scaled by IS-V.

Changes from Michele's original implementation (commit 1a29efe):
- Imports `FrameCapacity` from `src.capacity.results`; the old `src.capacity.capacity` module did not
  exist, so the module could not be imported.
- Reads the `FrameCapacity` curve fields (`disp`, `base_shear`, `mass`); objects with
  `yielding`/`ultimate`/`base_shear`/`acc_capacity` attributes are still accepted, as `_LegacyCapacity`
  (pending deprecation: it is a parameter type, so it cannot carry the `deprecated` decorator; no current
  code produces such objects, pass a `FrameCapacity` instead).
- Spectra are sampled with the vectorised `get_spectral_accelerations` and `get_spectral_displacements`.
- `colors` and `save_path` are optional (`None` defaults, no mutable default); y label fixed to [kN]
  (was [kNm]); docstrings in Google style.
"""
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

import matplotlib.pyplot as plt
import numpy as np

from src.capacity.results import FrameCapacity
from src.hazard import SeismicHazard
from src.performance.capacity_demand import G


class _LegacyCapacity(Protocol):
    """
    Pre-FrameCapacity layout: three-point curve with a flat plateau (displacement [m], base shear [kN])

    Pending deprecation: kept for old capacity objects only; use `FrameCapacity`.
    """
    @property
    def name(self) -> str: ...

    @property
    def yielding(self) -> float: ...

    @property
    def ultimate(self) -> float: ...

    @property
    def base_shear(self) -> float: ...

    @property
    def acc_capacity(self) -> float: ...


def _base_shear_curve(capacity: FrameCapacity | _LegacyCapacity) -> tuple[Sequence[float], Sequence[float]]:
    """Displacements [m] and base shears [kN] of the curve"""
    if isinstance(capacity, FrameCapacity):
        return capacity.disp, capacity.base_shear
    return [0, capacity.yielding, capacity.ultimate], [0, capacity.base_shear, capacity.base_shear]


def _adrs_curve(capacity: FrameCapacity | _LegacyCapacity) -> tuple[Sequence[float], Sequence[float]]:
    """Displacements [m] and spectral accelerations [g] of the curve"""
    if isinstance(capacity, FrameCapacity):
        return capacity.disp, [base_shear / capacity.mass / G for base_shear in capacity.base_shear]
    return [0, capacity.yielding, capacity.ultimate], [0, capacity.acc_capacity, capacity.acc_capacity]


def plot_base_shear(capacity_curves: list[FrameCapacity | _LegacyCapacity],
                    colors: list[Any] | None = None,
                    save_path: Path | None = None) -> None:
    """
    Plots the capacity curves

    Args:
        capacity_curves (list): capacity curves to be plotted [m, kN]
        colors (list, optional): color of each curve, as defined by matplotlib; curves without
            a color are not drawn
        save_path (Path, optional): path where the figure is saved; if omitted, the figure is displayed

    Returns:
        None
    """

    if colors is None:
        colors = []

    for capacity, color in zip(capacity_curves, colors):
        disp, base_shear = _base_shear_curve(capacity)
        plt.plot(
            disp,
            base_shear,
            label=capacity.name,
            color=color
        )

    plt.title('Capacity Curves')
    plt.ylabel('Base Shear [kN]')
    plt.xlabel('Displacement [m]')
    plt.legend()
    plt.xlim(left = 0)
    plt.ylim(bottom = 0)
    plt.grid(
        True,
        linestyle='--'
    )
    if save_path is not None:
        plt.savefig(save_path)
    else:
        plt.show()

    plt.clf()


def plot_ADRS(capacity: FrameCapacity | _LegacyCapacity,
              SLV_spectra: SeismicHazard,
              IS_V: float,
              SLD_spectra: SeismicHazard | None = None,
              IS_D: float = 1.,
              save_path: Path | None = None) -> None:
    """
    Plots the ADRS spectra for the capacity curve

    Args:
        capacity (FrameCapacity | _LegacyCapacity): capacity curve [m, kN]
        SLV_spectra (SeismicHazard): life-safety spectrum
        IS_V (float): IS-V ratio of the capacity curve, which scales the SLV (and SLD) spectra [-]
        SLD_spectra (SeismicHazard, optional): damage-limit spectrum
        IS_D (float, optional): IS-D ratio of the capacity curve [-]. Not used by the plot.
        save_path (Path, optional): path where the figure is saved; if omitted, the figure is displayed

    Returns:
        None
    """
    # Plot capacity curve
    spectral_disp, spectral_acc = _adrs_curve(capacity)
    plt.plot(
        spectral_disp,
        spectral_acc,
        label='SLaMA',
        color='r'
    )
    periods_SLV = SLV_spectra.periods_array(
        max_period=3.,
        npoints=40
    )
    disp_SLV = np.asarray(SLV_spectra.get_spectral_displacements(periods_SLV, 0.1))
    disp_SLV = np.append(disp_SLV, disp_SLV[-1])
    acc_SLV = np.append(SLV_spectra.get_spectral_accelerations(periods_SLV, 0.1), 0.)
    # Plot SLV unscaled
    plt.plot(
        disp_SLV,
        acc_SLV,
        label='SLV unscaled',
        color='0.6',
        linestyle='--'
    )
    plt.plot(
        disp_SLV * IS_V,
        acc_SLV * IS_V,
        label='SLV scaled',
        color='k'
    )
    if SLD_spectra is not None:
        periods_SLD = SLD_spectra.periods_array(
            max_period=3.,
            npoints=40
        )
        disp_SLD = np.asarray(SLD_spectra.get_spectral_displacements(periods_SLD, 0.1))
        disp_SLD = np.append(disp_SLD, disp_SLD[-1])
        acc_SLD = np.append(SLD_spectra.get_spectral_accelerations(periods_SLD, 0.1), 0.)
        plt.plot(
            disp_SLD,
            acc_SLD,
            label='SLD unscaled',
            color='0.8',
            linestyle='--'
        )
        plt.plot(
            disp_SLD * IS_V,
            acc_SLD * IS_V,
            label='SLD scaled',
            color='k'
        )

    plt.title('ADRS')
    plt.ylabel('Spectral Acceleration [g]')
    plt.xlabel('Spectral Displacement [m]')
    plt.legend()
    plt.xlim(left = 0)
    plt.ylim(bottom = 0)

    if save_path is not None:
        plt.savefig(save_path)
    else:
        plt.show()

    plt.clf()
