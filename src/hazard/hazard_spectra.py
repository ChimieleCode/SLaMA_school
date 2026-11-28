"""
Interface of the seismic demand used by the performance assessment.

`SeismicHazard` is the abstract base of the elastic response spectra of a site: accelerations [g],
displacements [m] and periods [s], for a given damping ratio and scale factor.

Changes from Michele's original implementation (commit 1a29efe):
- Abstract methods now document their arguments and units (they were bare `pass`), and
  `periods_array` is typed `list[float]` instead of `typing.List`.
- New `get_spectral_accelerations` and `get_spectral_displacements`: array versions with a default
  that loops over the scalar methods; implementations may override them with vectorised code.
"""
from abc import ABC, abstractmethod

import numpy as np
from numpy.typing import ArrayLike, NDArray


class SeismicHazard(ABC):
    """
    Elastic response spectra of a site: accelerations in g, displacements in m, periods in s
    """

    @abstractmethod
    def get_spectral_acceleration(self, period: float, damping: float = .05, scale_factor: float = 1.) -> float:
        """
        Computes the spectral acceleration

        Args:
            period (float): period at which the spectrum is evaluated [s]
            damping (float, optional): equivalent viscous damping ratio [-]. Defaults to 0.05.
            scale_factor (float, optional): scale factor for the spectrum. Defaults to 1.

        Returns:
            float: spectral acceleration [g]
        """

    @abstractmethod
    def get_spectral_displacement(self, period: float, damping: float = .05, scale_factor: float = 1.) -> float:
        """
        Computes the spectral displacement

        Args:
            period (float): period at which the spectrum is evaluated [s]
            damping (float, optional): equivalent viscous damping ratio [-]. Defaults to 0.05.
            scale_factor (float, optional): scale factor for the spectrum. Defaults to 1.

        Returns:
            float: spectral displacement [m]
        """

    @abstractmethod
    def periods_array(self, max_period: float = 4., npoints: int = 20) -> list[float]:
        """
        Computes the periods at which the spectra are sampled

        Args:
            max_period (float, optional): max period of the list [s]. Defaults to 4.
            npoints (int, optional): number of regularly spaced periods. Defaults to 20.

        Returns:
            list[float]: sorted periods [s]
        """

    def get_spectral_accelerations(
            self, periods: ArrayLike, damping: float = .05, scale_factor: float = 1.) -> NDArray[np.float64]:
        """
        Computes the spectral acceleration at many periods; subclasses may override it with a vectorised version

        Args:
            periods (ArrayLike): periods at which the spectrum is evaluated [s]
            damping (float, optional): equivalent viscous damping ratio [-]. Defaults to 0.05.
            scale_factor (float, optional): scale factor for the spectrum. Defaults to 1.

        Returns:
            NDArray[np.float64]: spectral accelerations [g], one per period
        """
        return np.array(
            [self.get_spectral_acceleration(float(period), damping, scale_factor) for period in np.ravel(periods)]
        ).reshape(np.shape(periods))

    def get_spectral_displacements(
            self, periods: ArrayLike, damping: float = .05, scale_factor: float = 1.) -> NDArray[np.float64]:
        """
        Computes the spectral displacement at many periods; subclasses may override it with a vectorised version

        Args:
            periods (ArrayLike): periods at which the spectrum is evaluated [s]
            damping (float, optional): equivalent viscous damping ratio [-]. Defaults to 0.05.
            scale_factor (float, optional): scale factor for the spectrum. Defaults to 1.

        Returns:
            NDArray[np.float64]: spectral displacements [m], one per period
        """
        return np.array(
            [self.get_spectral_displacement(float(period), damping, scale_factor) for period in np.ravel(periods)]
        ).reshape(np.shape(periods))
