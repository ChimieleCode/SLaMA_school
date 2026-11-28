"""
Seismic hazard: elastic response spectra.

Re-exports the `SeismicHazard` interface and its NTC2018 implementation.

Changes from Michele's original implementation (commit 1a29efe):
- Defines `__all__`; the import order is sorted. Exports are the same.
"""
from .code_NTC2018_spectra import NTC2018SeismicHazard
from .hazard_spectra import SeismicHazard

__all__ = ['NTC2018SeismicHazard', 'SeismicHazard']
