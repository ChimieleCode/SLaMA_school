"""
Matplotlib plots of capacity curves, demand spectra and PAM.

Re-exports `plot_base_shear`, `plot_ADRS` and `plot_PAM`.

Changes from Michele's original implementation (commit 1a29efe):
- Defines `__all__`, so the three plotting functions are exported explicitly.
"""
from .capacity_curves import plot_ADRS, plot_base_shear
from .expected_annual_loss_curve import plot_PAM

__all__ = ['plot_ADRS', 'plot_PAM', 'plot_base_shear']
