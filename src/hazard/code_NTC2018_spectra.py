# ruff: noqa: N999
"""
Elastic response spectra of the Italian building code NTC2018 (horizontal component).

`NTC2018SeismicHazard` computes the soil and topographic coefficients, the corner periods Tb, Tc, Td
[s] and the spectral acceleration [g] and displacement [m], for one period or for arrays of periods.

Changes from Michele's original implementation (commit 1a29efe):
- Receives `NTC2018HazardParameters` (a dataclass) instead of the pydantic `NTC2018HazardInput`;
  the class is a frozen dataclass, and `__hazard_input` is the public field `hazard_input`.
- `@property @cache` replaced by `cached_property`, and `@cache` on the methods by a per-instance
  memo, so cached values no longer keep every instance alive.
- A negative or non-numeric period raises `ValueError` (it returned `None`); unknown soil or
  topographic categories raise `ValueError`.
- New vectorised `get_spectral_accelerations` and `get_spectral_displacements` (`np.piecewise`);
  same values as the scalar methods, up to float rounding.
- The damping correction `eta` and the peak value are computed once per call (`_eta`).
"""
import math
from dataclasses import dataclass
from functools import cached_property, wraps

import numpy as np
from numpy.typing import ArrayLike, NDArray

from src.enums import SoilCategory, TopographicCategory
from src.hazard.hazard_spectra import SeismicHazard
from src.hazard.parameters import NTC2018HazardParameters

# gravity acceleration [m/s²]
G = 9.81


def _per_instance_cache(method):
    """
    Memoises a method in a dict stored on each instance, so that the cache
    does not keep instances alive

    Args:
        method: method of an object with a writable `__dict__`; its arguments must be hashable
    """
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        memo = self.__dict__.setdefault('_memo', {})
        key = (method.__name__, args, tuple(sorted(kwargs.items())))
        if key not in memo:
            memo[key] = method(self, *args, **kwargs)
        return memo[key]
    return wrapper


@dataclass(frozen=True, eq=False)
class NTC2018SeismicHazard(SeismicHazard):
    """
    Elastic horizontal spectrum of NTC2018 for a site

    Accelerations are in g and displacements in m, as functions of the period [s].

    Attributes:
        hazard_input (NTC2018HazardParameters): ag [g], F0 [-], Tc* [s], soil and topographic categories
    """
    hazard_input: NTC2018HazardParameters

    @cached_property
    def Cc(self) -> float:
        """
        Returns the Cc NTC2018 coefficient [-] of the soil category

        Raises:
            ValueError: unknown soil category
        """
        if self.hazard_input.soil_category == SoilCategory.SoilA:
            return 1.

        if self.hazard_input.soil_category == SoilCategory.SoilB:
            return 1.1 * self.hazard_input.Tc_star**-0.2

        if self.hazard_input.soil_category == SoilCategory.SoilC:
            return 1.05 * self.hazard_input.Tc_star**-0.33

        if self.hazard_input.soil_category == SoilCategory.SoilD:
            return 1.25 * self.hazard_input.Tc_star**-0.5

        if self.hazard_input.soil_category == SoilCategory.SoilE:
            return 1.15 * self.hazard_input.Tc_star**-0.4

        raise ValueError(f'Unknown soil category: {self.hazard_input.soil_category}')

    @cached_property
    def Tc(self) -> float:
        """
        Returns the period at the end of the plateau, Tc [s]
        """
        return self.Cc * self.hazard_input.Tc_star

    @cached_property
    def Tb(self) -> float:
        """
        Returns the period at the start of the plateau, Tb [s]
        """
        return self.Tc/3

    @cached_property
    def Td(self) -> float:
        """
        Returns the period at the start of the constant displacement range, Td [s]
        """
        return 4. * self.hazard_input.ag + 1.6

    @cached_property
    def Ss(self) -> float:
        """
        Returns the soil amplification coefficient Ss [-]

        Raises:
            ValueError: unknown soil category
        """
        if self.hazard_input.soil_category == SoilCategory.SoilA:
            return 1.

        if self.hazard_input.soil_category == SoilCategory.SoilB:
            return min(
                1.2,
                max(
                    1.,
                    1.4 - 0.4 * self.hazard_input.F0 * self.hazard_input.ag
                )
            )

        if self.hazard_input.soil_category == SoilCategory.SoilC:
            return min(
                1.5,
                max(
                    1.,
                    1.7 - 0.6 * self.hazard_input.F0 * self.hazard_input.ag
                )
            )

        if self.hazard_input.soil_category == SoilCategory.SoilD:
            return min(
                1.8,
                max(
                    0.9,
                    2.4 - 1.5 * self.hazard_input.F0 * self.hazard_input.ag
                )
            )

        if self.hazard_input.soil_category == SoilCategory.SoilE:
            return min(
                1.6,
                max(
                    1.,
                    2. - 1.1 * self.hazard_input.F0 * self.hazard_input.ag
                )
            )

        raise ValueError(f'Unknown soil category: {self.hazard_input.soil_category}')

    @cached_property
    def St(self) -> float:
        """
        Returns the topographic amplification coefficient St [-]

        Raises:
            ValueError: unknown topographic category
        """
        if self.hazard_input.topographic_category == TopographicCategory.CatT1:
            return 1.

        if self.hazard_input.topographic_category == TopographicCategory.CatT2:
            return 1.2

        if self.hazard_input.topographic_category == TopographicCategory.CatT3:
            return 1.2

        if self.hazard_input.topographic_category == TopographicCategory.CatT4:
            return 1.4

        raise ValueError(f'Unknown topographic category: {self.hazard_input.topographic_category}')

    def _eta(self, damping: float, scale_factor: float) -> float:
        """Damping correction factor of the spectrum, scaled by `scale_factor`"""
        return scale_factor * max(
            0.55,
            math.sqrt(10/(5 + damping * 100))
        )

    @_per_instance_cache
    def get_spectral_acceleration(self, period: float, damping: float = .05, scale_factor: float = 1.) -> float:
        """
        Computes the spectral acceleration

        Args:
            period (float): the period at which the spectral acceleration is evaluated [s]
            damping (float, optional): the equivalent viscous damping ratio [-]. Defaults to 0.05.
            scale_factor (float, optional): the scale factor for the spectra. Defaults to 1.

        Returns:
            float: spectral acceleration [g]

        Raises:
            ValueError: the period is negative or not a number
        """
        if not period >= 0:
            raise ValueError(f'period must be a non-negative number, got {period}')

        eta = self._eta(damping, scale_factor)
        peak = self.hazard_input.ag * self.Ss * self.St * eta * self.hazard_input.F0
        if period < self.Tb:
            return (
                peak
                * (period/self.Tb + 1/(eta * self.hazard_input.F0) * (1 - period/self.Tb))
            )
        if period < self.Tc:
            return peak

        if period < self.Td:
            return peak * self.Tc/period

        return peak * self.Tc * self.Td/period**2

    def get_spectral_accelerations(
            self, periods: ArrayLike, damping: float = .05, scale_factor: float = 1.) -> NDArray[np.float64]:
        """
        Computes the spectral acceleration at many periods at once

        Args:
            periods (ArrayLike): periods at which the spectrum is evaluated [s]
            damping (float, optional): the equivalent viscous damping ratio [-]. Defaults to 0.05.
            scale_factor (float, optional): the scale factor for the spectra. Defaults to 1.

        Returns:
            NDArray[np.float64]: spectral accelerations [g], one per period

        Raises:
            ValueError: a period is negative or not a number
        """
        periods = np.asarray(periods, dtype=float)
        if not np.all(periods >= 0):
            raise ValueError('periods must be non-negative numbers')

        eta = self._eta(damping, scale_factor)
        peak = self.hazard_input.ag * self.Ss * self.St * eta * self.hazard_input.F0
        return np.piecewise(
            periods,
            [periods < self.Tb, (self.Tb <= periods) & (periods < self.Tc),
             (self.Tc <= periods) & (periods < self.Td), periods >= self.Td],
            [
                lambda t: peak * (t/self.Tb + 1/(eta * self.hazard_input.F0) * (1 - t/self.Tb)),
                peak,
                lambda t: peak * self.Tc/t,
                lambda t: peak * self.Tc * self.Td/t**2,
            ]
        )

    @_per_instance_cache
    def get_spectral_displacement(self, period: float, damping: float = .05, scale_factor: float = 1.) -> float:
        """
        Computes the spectral displacement

        Args:
            period (float): the period at which the spectral displacement is evaluated [s]
            damping (float, optional): the equivalent viscous damping ratio [-]. Defaults to 0.05.
            scale_factor (float, optional): the scale factor for the spectra. Defaults to 1.

        Returns:
            float: spectral displacement [m]

        Raises:
            ValueError: the period is negative or not a number
        """
        spectral_acc = self.get_spectral_acceleration(period, damping, scale_factor)
        return G * period**2 / (4 * math.pi**2) * spectral_acc

    def get_spectral_displacements(
            self, periods: ArrayLike, damping: float = .05, scale_factor: float = 1.) -> NDArray[np.float64]:
        """
        Computes the spectral displacement at many periods at once

        Args:
            periods (ArrayLike): periods at which the spectrum is evaluated [s]
            damping (float, optional): the equivalent viscous damping ratio [-]. Defaults to 0.05.
            scale_factor (float, optional): the scale factor for the spectra. Defaults to 1.

        Returns:
            NDArray[np.float64]: spectral displacements [m], one per period

        Raises:
            ValueError: a period is negative or not a number
        """
        periods = np.asarray(periods, dtype=float)
        return G * periods**2 / (4 * math.pi**2) * self.get_spectral_accelerations(periods, damping, scale_factor)

    @_per_instance_cache
    def periods_array(self, max_period: float = 4., npoints: int = 20) -> list[float]:
        """
        Computes a list of periods at which the spectra is going to be evaluated

        Args:
            max_period (float, optional): max period of the list [s]. Defaults to 4.
            npoints (int, optional): number of equally spaced periods in the list, excluding 0, Tb, Tc, Td.
                Defaults to 20.

        Returns:
            list[float]: sorted periods [s] including 0, Tb, Tc and Td
        """
        periods = {max_period/npoints * (i + 1) for i in range(npoints)}
        periods.add(0.)
        periods.add(self.Tb)
        periods.add(self.Tc)
        periods.add(self.Td)
        return sorted(periods)
