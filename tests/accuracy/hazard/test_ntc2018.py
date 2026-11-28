"""
Tests of the NTC2018 spectra: corner periods, coefficients, branches of the spectrum, caching.

Added before the refactor as a regression net (commit 23d2015); changes since:
- The hazard is built from `NTC2018HazardParameters` via `to_hazard_parameters`; a negative period
  now raises `ValueError` (was `None`), and the vectorised spectra are checked against the scalar ones.
"""
import itertools
import math
import unittest

import numpy as np

from src.hazard import NTC2018SeismicHazard, SeismicHazard
from src.io.mappers import to_hazard_parameters
from src.io.schemas.hazard_input import NTC2018HazardInput
from tests.support import fixtures as fx
from tests.support import snapshots

G = 9.81


def hazard(soil='B', topo='T1', ag=0.2, F0=2.5, Tc_star=0.3) -> NTC2018SeismicHazard:
    return NTC2018SeismicHazard(to_hazard_parameters(NTC2018HazardInput(
        ag=ag, F0=F0, Tc_star=Tc_star, Cu=1., Vn=50, soil_category=soil, topographic_category=topo
    )))


class SoilAndTopographyCoefficientTests(unittest.TestCase):
    """NTC2018 Table 3.2.IV (Ss, Cc) and Table 3.2.V (St)."""

    def test_Cc_per_soil_category(self):
        t = 0.3
        expected = {'A': 1., 'B': 1.1 * t ** -0.2, 'C': 1.05 * t ** -0.33, 'D': 1.25 * t ** -0.5, 'E': 1.15 * t ** -0.4}
        for soil, value in expected.items():
            with self.subTest(soil=soil):
                self.assertAlmostEqual(hazard(soil).Cc, value, places=12)

    def test_Ss_per_soil_category_inside_the_clamps(self):
        ag, F0 = 0.2, 2.5      # F0 * ag = 0.5
        expected = {'A': 1., 'B': 1.4 - 0.4 * 0.5, 'C': 1.7 - 0.6 * 0.5, 'D': 2.4 - 1.5 * 0.5, 'E': 2.0 - 1.1 * 0.5}
        for soil, value in expected.items():
            with self.subTest(soil=soil):
                self.assertAlmostEqual(hazard(soil, ag=ag, F0=F0).Ss, value, places=12)

    def test_Ss_is_capped_for_low_seismicity(self):
        caps = {'B': 1.2, 'C': 1.5, 'D': 1.8, 'E': 1.6}
        for soil, cap in caps.items():
            with self.subTest(soil=soil):
                self.assertEqual(hazard(soil, ag=0.01, F0=2.4).Ss, cap)

    def test_Ss_has_a_lower_bound_for_high_seismicity(self):
        floors = {'B': 1., 'C': 1., 'D': 0.9, 'E': 1.}
        for soil, floor in floors.items():
            with self.subTest(soil=soil):
                self.assertEqual(hazard(soil, ag=0.45, F0=3.0).Ss, floor)

    def test_topographic_coefficient(self):
        expected = {'T1': 1., 'T2': 1.2, 'T3': 1.2, 'T4': 1.4}
        for topo, value in expected.items():
            with self.subTest(topo=topo):
                self.assertEqual(hazard(topo=topo).St, value)

    def test_period_limits(self):
        h = hazard('B', ag=0.2, Tc_star=0.3)
        cc = 1.1 * 0.3 ** -0.2
        self.assertAlmostEqual(h.Tc, cc * 0.3, places=12)
        self.assertAlmostEqual(h.Tb, cc * 0.3 / 3., places=12)
        self.assertAlmostEqual(h.Td, 4. * 0.2 + 1.6, places=12)


class SpectralAccelerationTests(unittest.TestCase):
    """Soil B, T1, ag = 0.2 g, F0 = 2.5: S = 1.2, plateau = 0.2 * 1.2 * 2.5 = 0.6 g (eta = 1)."""

    def setUp(self):
        self.h = hazard('B', 'T1', ag=0.2, F0=2.5, Tc_star=0.3)
        self.plateau = 0.2 * 1.2 * 1. * 2.5

    def test_zero_period_gives_the_peak_ground_acceleration(self):
        self.assertAlmostEqual(self.h.get_spectral_acceleration(0.), 0.2 * 1.2, places=12)

    def test_linear_branch_before_Tb(self):
        t = 0.5 * self.h.Tb
        expected = self.plateau * (0.5 + 1. / 2.5 * 0.5)
        self.assertAlmostEqual(self.h.get_spectral_acceleration(t), expected, places=12)

    def test_plateau_between_Tb_and_Tc(self):
        for t in (self.h.Tb, 0.5 * (self.h.Tb + self.h.Tc), self.h.Tc * (1 - 1e-12)):
            with self.subTest(t=t):
                self.assertAlmostEqual(self.h.get_spectral_acceleration(t), self.plateau, places=9)

    def test_velocity_branch_between_Tc_and_Td(self):
        t = 1.5
        self.assertAlmostEqual(self.h.get_spectral_acceleration(t), self.plateau * self.h.Tc / t, places=12)

    def test_displacement_branch_after_Td(self):
        t = 3.0
        self.assertAlmostEqual(self.h.get_spectral_acceleration(t), self.plateau * self.h.Tc * self.h.Td / t ** 2, places=12)

    def test_spectrum_is_continuous_at_the_corner_periods(self):
        for corner in (self.h.Tb, self.h.Tc, self.h.Td):
            with self.subTest(corner=corner):
                below = self.h.get_spectral_acceleration(corner * (1 - 1e-9))
                at = self.h.get_spectral_acceleration(corner)
                self.assertAlmostEqual(below, at, places=6)

    def test_spectrum_is_non_increasing_after_the_plateau(self):
        periods = np.linspace(self.h.Tc, 4., 50)
        values = [self.h.get_spectral_acceleration(float(t)) for t in periods]
        self.assertTrue(all(a >= b - 1e-12 for a, b in itertools.pairwise(values)))

    def test_negative_period_is_rejected(self):
        with self.assertRaises(ValueError):
            self.h.get_spectral_acceleration(-0.1)
        with self.assertRaises(ValueError):
            self.h.get_spectral_accelerations([0.1, -0.1])

    def test_vectorised_spectra_match_the_scalar_ones(self):
        periods = self.h.periods_array(max_period=4., npoints=40)
        for damping, scale in ((0.05, 1.), (0.1, 0.7)):
            with self.subTest(damping=damping, scale=scale):
                np.testing.assert_allclose(
                    self.h.get_spectral_accelerations(periods, damping, scale),
                    [self.h.get_spectral_acceleration(t, damping, scale) for t in periods], rtol=1e-12)
                np.testing.assert_allclose(
                    self.h.get_spectral_displacements(periods, damping, scale),
                    [self.h.get_spectral_displacement(t, damping, scale) for t in periods], rtol=1e-12)

    def test_damping_correction_factor_eta(self):
        # eta = sqrt(10 / (5 + xi%)) applied to the plateau
        eta = math.sqrt(10. / (5. + 10.))
        self.assertAlmostEqual(self.h.get_spectral_acceleration(1.0, damping=0.10) / self.h.get_spectral_acceleration(1.0),
                               eta, places=12)

    def test_eta_has_a_lower_bound_of_055(self):
        self.assertAlmostEqual(self.h.get_spectral_acceleration(1.0, damping=0.5) / self.h.get_spectral_acceleration(1.0),
                               0.55, places=12)

    def test_scale_factor_multiplies_eta(self):
        self.assertAlmostEqual(self.h.get_spectral_acceleration(1.0, scale_factor=0.7) / self.h.get_spectral_acceleration(1.0),
                               0.7, places=12)

    def test_soil_amplifies_the_plateau_relative_to_rock(self):
        rock = hazard('A').get_spectral_acceleration(self.h.Tb)
        soft = hazard('C').get_spectral_acceleration(hazard('C').Tb)
        self.assertGreater(soft, rock)

    def test_topography_scales_the_whole_spectrum(self):
        flat = hazard(topo='T1').get_spectral_acceleration(1.0)
        slope = hazard(topo='T4').get_spectral_acceleration(1.0)
        self.assertAlmostEqual(slope / flat, 1.4, places=12)


class SpectralDisplacementTests(unittest.TestCase):

    def setUp(self):
        self.h = hazard()

    def test_displacement_is_derived_from_the_pseudo_acceleration(self):
        for t in (0.3, 1.0, 2.5):
            with self.subTest(t=t):
                expected = G * t ** 2 / (4 * math.pi ** 2) * self.h.get_spectral_acceleration(t)
                self.assertAlmostEqual(self.h.get_spectral_displacement(t), expected, places=12)

    def test_displacement_is_zero_at_zero_period(self):
        self.assertEqual(self.h.get_spectral_displacement(0.), 0.)

    def test_damping_and_scale_are_forwarded(self):
        self.assertAlmostEqual(
            self.h.get_spectral_displacement(1.0, 0.1, 0.8) / self.h.get_spectral_displacement(1.0),
            math.sqrt(10. / 15.) * 0.8, places=12
        )

    def test_displacement_grows_until_Td_then_plateaus(self):
        values = [self.h.get_spectral_displacement(t) for t in (0.5, 1.0, 2.0)]
        self.assertLess(values[0], values[1])
        self.assertLess(values[1], values[2])
        late = [self.h.get_spectral_displacement(t) for t in (self.h.Td, 3.5, 6.0)]
        np.testing.assert_allclose(late, [late[0]] * 3, rtol=1e-12)


class PeriodsArrayTests(unittest.TestCase):

    def setUp(self):
        self.h = hazard()

    def test_regular_grid_plus_characteristic_periods(self):
        periods = self.h.periods_array(max_period=4., npoints=4)
        expected = sorted({0., self.h.Tb, self.h.Tc, self.h.Td, 1., 2., 3., 4.})
        np.testing.assert_allclose(periods, expected, rtol=1e-12)

    def test_periods_are_sorted_and_unique(self):
        periods = self.h.periods_array()
        self.assertEqual(periods, sorted(set(periods)))

    def test_default_grid_has_twenty_points_plus_corners(self):
        self.assertEqual(len(self.h.periods_array()), 20 + 4 - sum(
            1 for c in (self.h.Tb, self.h.Tc, self.h.Td) if any(abs(c - 0.2 * (i + 1)) < 1e-12 for i in range(20))
        ))

    def test_grid_contains_zero_and_max_period(self):
        periods = self.h.periods_array(max_period=3., npoints=10)
        self.assertEqual(periods[0], 0.)
        self.assertAlmostEqual(periods[-1], 3., places=12)


class AbstractInterfaceTests(unittest.TestCase):

    def test_abstract_hazard_cannot_be_instantiated(self):
        with self.assertRaises(TypeError):
            SeismicHazard()

    def test_ntc2018_implements_the_interface(self):
        self.assertIsInstance(hazard(), SeismicHazard)


class HazardGoldenTests(unittest.TestCase):

    def test_spectra_match_golden(self):
        fx.assert_close(self, snapshots.hazard_snapshot(), fx.load_golden('hazard'), rtol=fx.RTOL_CLOSED_FORM)


if __name__ == '__main__':
    unittest.main()
