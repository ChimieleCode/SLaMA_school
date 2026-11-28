"""
Tests that the plots run on `FrameCapacity` curves and on attribute-style capacities, and are saved.

Added before the refactor as a regression net (commit 23d2015); changes since:
- Unchanged; the compatibility shim for the missing `src.capacity.capacity` module is no longer needed.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import matplotlib.pyplot as plt

from src.plotting.capacity_curves import plot_ADRS, plot_base_shear
from src.plotting.expected_annual_loss_curve import plot_PAM
from tests.accuracy.hazard.test_ntc2018 import hazard


def legacy_capacity() -> SimpleNamespace:
    """The attribute layout the plotting code expects (yielding / ultimate / base_shear / acc_capacity)."""
    return SimpleNamespace(name='SLaMA', yielding=0.03, ultimate=0.12, base_shear=400., acc_capacity=0.45)


class PlotTestCase(unittest.TestCase):

    def setUp(self):
        plt.close('all')
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'figure.png'

    def tearDown(self):
        plt.close('all')
        self.tmp.cleanup()

    def assertSaved(self):
        self.assertTrue(self.path.exists())
        self.assertGreater(self.path.stat().st_size, 1000)


class PlotBaseShearTests(PlotTestCase):

    def test_saves_a_figure(self):
        plot_base_shear([legacy_capacity()], colors=['r'], save_path=self.path)
        self.assertSaved()

    def test_several_curves(self):
        other = legacy_capacity()
        other.name, other.base_shear = 'other', 250.
        plot_base_shear([legacy_capacity(), other], colors=['r', 'b'], save_path=self.path)
        self.assertSaved()

    def test_axes_are_cleared_after_saving(self):
        plot_base_shear([legacy_capacity()], colors=['r'], save_path=self.path)
        self.assertEqual(len(plt.gca().lines), 0)

    def test_without_a_save_path_the_figure_is_shown(self):
        # Agg backend: show() is a no-op, the call must simply not raise
        plot_base_shear([legacy_capacity()], colors=['r'])


class PlotADRSTests(PlotTestCase):

    def test_saves_a_figure_with_a_single_spectrum(self):
        plot_ADRS(legacy_capacity(), hazard('B'), IS_V=0.8, save_path=self.path)
        self.assertSaved()

    def test_saves_a_figure_with_both_spectra(self):
        plot_ADRS(legacy_capacity(), hazard('B'), IS_V=0.8, SLD_spectra=hazard('A', ag=0.05), IS_D=1.1, save_path=self.path)
        self.assertSaved()


class PlotPAMTests(PlotTestCase):

    PAM: ClassVar[dict] = {'frequencies': (0.1, 0.05, 0.02, 0.005, 0.002, 0.002), 'loss_ratios': (0., 0.07, 0.15, 0.5, 0.8, 1.), 'PAM': 1.0}

    def test_saves_a_figure(self):
        plot_PAM(self.PAM, 'k', self.path)
        self.assertSaved()

    def test_curve_uses_frequencies_and_loss_ratios(self):
        from src.plotting import expected_annual_loss_curve as module
        captured = {}
        original = module.plt.clf

        def capture_then_clear():
            line = module.plt.gca().lines[0]
            captured.update(x=list(line.get_xdata()), y=list(line.get_ydata()))
            original()

        module.plt.clf = capture_then_clear
        try:
            plot_PAM(self.PAM, 'k', self.path)
        finally:
            module.plt.clf = original
        self.assertEqual(captured['x'], list(self.PAM['frequencies']))
        self.assertEqual(captured['y'], list(self.PAM['loss_ratios']))


if __name__ == '__main__':
    unittest.main()
