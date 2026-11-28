"""
Tests of IS-V, IS-D, PAM, damping and risk classes against hand calculations.

Added before the refactor as a regression net (commit 23d2015); changes since:
- `FrameCapacity` and `RiskClass` imported from `src.capacity.results` and `src.enums`; checks unchanged.
"""
import itertools
import math
import unittest

import numpy as np

from src.capacity.results import FrameCapacity
from src.enums import RiskClass
from src.hazard import SeismicHazard
from src.performance import (
    compute_ISD,
    compute_ISV,
    compute_PAM,
    get_ISV_risk_class,
    get_PAM_risk_class,
    get_risk_class,
)
from src.performance.capacity_demand import get_damping
from tests.support import fixtures as fx
from tests.support import snapshots

G = 9.81


class RecordingHazard(SeismicHazard):
    """Constant spectrum that records how it is queried."""

    def __init__(self, value=0.5):
        self.value = value
        self.calls = []

    def get_spectral_acceleration(self, period, damping=.05, scale_factor=1.):
        self.calls.append((period, damping))
        return self.value

    def get_spectral_displacement(self, period, damping=.05, scale_factor=1.):
        return self.value

    def periods_array(self, max_period=4., npoints=20):
        return [0.]


def capacity(mass=300., disp=(0.02, 0.10), base_shear=(400., 520.)) -> FrameCapacity:
    return FrameCapacity(name='c', mass=mass, disp=list(disp), base_shear=list(base_shear))


class DampingTests(unittest.TestCase):
    """NZSEE C2 table: ductility (1, 1.25, 2, 3, 6) -> added damping (0, 2, 6, 8, 10) %."""

    def assertDamping(self, ductility, added_percent):
        self.assertAlmostEqual(get_damping(ductility), 0.05 + 0.01 * added_percent, places=12)

    def test_elastic_response_has_five_percent(self):
        self.assertDamping(0.5, 0.)
        self.assertDamping(1., 0.)

    def test_table_nodes(self):
        for ductility, added in ((1.25, 2.), (2., 6.), (3., 8.), (6., 10.)):
            with self.subTest(ductility=ductility):
                self.assertDamping(ductility, added)

    def test_linear_interpolation_between_nodes(self):
        self.assertDamping(1.125, 1.)       # midway between (1, 0) and (1.25, 2)
        self.assertDamping(1.625, 4.)       # midway between (1.25, 2) and (2, 6)
        self.assertDamping(4.5, 9.)         # midway between (3, 8) and (6, 10)

    def test_damping_saturates_above_ductility_six(self):
        self.assertDamping(6.5, 10.)
        self.assertDamping(50., 10.)
        self.assertDamping(float('inf'), 10.)

    def test_damping_is_monotonic(self):
        values = [get_damping(d) for d in np.linspace(0.5, 8., 80)]
        self.assertTrue(all(a <= b + 1e-15 for a, b in itertools.pairwise(values)))


class ISVTests(unittest.TestCase):

    def test_isv_is_capacity_acceleration_over_demand(self):
        cap, haz = capacity(), RecordingHazard(0.5)
        acc = 520. / 300. / G
        self.assertAlmostEqual(compute_ISV(cap, haz), acc / 0.5, places=12)

    def test_demand_is_evaluated_at_the_secant_period_and_ductility_damping(self):
        cap, haz = capacity(), RecordingHazard()
        compute_ISV(cap, haz)
        acc = 520. / 300. / G
        period = math.sqrt(0.10 / acc * 4 * math.pi ** 2 / G)
        damping = 0.05 + 0.01 * (8. + 2. * (5. - 3.) / 3.)         # ductility 5 -> 9.333 %
        self.assertEqual(len(haz.calls), 1)
        self.assertAlmostEqual(haz.calls[0][0], period, places=12)
        self.assertAlmostEqual(haz.calls[0][1], damping, places=12)

    def test_doubling_the_strength_doubles_isv_for_a_flat_spectrum_at_equal_ductility(self):
        base = compute_ISV(capacity(), RecordingHazard())
        stronger = compute_ISV(capacity(base_shear=(800., 1040.)), RecordingHazard())
        self.assertAlmostEqual(stronger / base, 2., places=12)

    def test_isv_is_independent_of_the_hazard_when_the_spectrum_scales(self):
        a = compute_ISV(capacity(), RecordingHazard(0.5))
        b = compute_ISV(capacity(), RecordingHazard(1.0))
        self.assertAlmostEqual(a / b, 2., places=12)


class ISDTests(unittest.TestCase):

    def test_isd_uses_the_first_point_of_the_curve(self):
        cap, haz = capacity(), RecordingHazard(0.5)
        acc = 400. / 300. / G
        self.assertAlmostEqual(compute_ISD(cap, haz), acc / 0.5, places=12)

    def test_demand_is_evaluated_at_the_elastic_secant_period_with_default_damping(self):
        cap, haz = capacity(), RecordingHazard()
        compute_ISD(cap, haz)
        acc = 400. / 300. / G
        period = math.sqrt(0.02 / acc * 4 * math.pi ** 2 / G)
        self.assertAlmostEqual(haz.calls[0][0], period, places=12)
        self.assertEqual(haz.calls[0][1], 0.05)


class PAMTests(unittest.TestCase):

    LOSS = (0., 0.07, 0.15, 0.5, 0.8, 1.)

    def expected(self, cap, sld_value, slv_value):
        isd = (400. / 300. / G) / sld_value if cap is None else (cap.base_shear[0] / cap.mass / G) / sld_value
        isv = (cap.base_shear[-1] / cap.mass / G) / slv_value
        sld = (50 * isd ** (1 / 0.41)) ** -1
        slv = (475 * isv ** (1 / 0.41)) ** -1
        freq = (0.1, min(0.1, 1.67 * sld), min(0.1, sld), slv, 0.49 * slv, 0.49 * slv)
        pam = sum((freq[i] - freq[i + 1]) * (self.LOSS[i + 1] + self.LOSS[i]) * 0.5 for i in range(4)) + freq[-1] * self.LOSS[-1]
        return freq, pam

    def test_pam_against_hand_computation(self):
        cap = capacity()
        result = compute_PAM(cap, [RecordingHazard(0.4), RecordingHazard(0.5)])
        freq, pam = self.expected(cap, 0.4, 0.5)
        np.testing.assert_allclose(result['frequencies'], freq, rtol=1e-12)
        self.assertAlmostEqual(result['PAM'], pam, places=12)
        self.assertEqual(result['loss_ratios'], self.LOSS)

    def test_sld_hazard_is_the_first_and_slv_hazard_the_last(self):
        sld, slv = RecordingHazard(0.4), RecordingHazard(0.5)
        compute_PAM(capacity(), [sld, slv])
        self.assertEqual(len(sld.calls), 1)
        self.assertEqual(len(slv.calls), 1)
        self.assertEqual(sld.calls[0][1], 0.05)         # ISD: elastic damping
        self.assertGreater(slv.calls[0][1], 0.05)       # ISV: ductility damping

    def test_exceedance_frequency_is_capped_at_the_first_return_period_of_the_curve(self):
        weak = capacity(base_shear=(10., 12.))
        result = compute_PAM(weak, [RecordingHazard(1.), RecordingHazard(1.)])
        self.assertEqual(result['frequencies'][0], 0.1)
        self.assertLessEqual(max(result['frequencies'][1:3]), 0.1)

    def test_last_two_frequencies_coincide_so_the_curve_closes_with_total_loss(self):
        result = compute_PAM(capacity(), [RecordingHazard(), RecordingHazard()])
        self.assertEqual(result['frequencies'][-1], result['frequencies'][-2])

    def test_stronger_building_has_lower_expected_loss(self):
        weak = compute_PAM(capacity(base_shear=(200., 260.)), [RecordingHazard(), RecordingHazard()])['PAM']
        strong = compute_PAM(capacity(base_shear=(800., 1040.)), [RecordingHazard(), RecordingHazard()])['PAM']
        self.assertGreater(weak, strong)

    def test_pam_is_positive(self):
        self.assertGreater(compute_PAM(capacity(), [RecordingHazard(), RecordingHazard()])['PAM'], 0.)


class RiskClassTests(unittest.TestCase):

    def test_isv_class_boundaries(self):
        cases = [
            (1.5, RiskClass.Ap), (1.0001, RiskClass.Ap), (1.0, RiskClass.A), (0.8001, RiskClass.A),
            (0.8, RiskClass.B), (0.6001, RiskClass.B), (0.6, RiskClass.C), (0.4501, RiskClass.C),
            (0.45, RiskClass.D), (0.3001, RiskClass.D), (0.3, RiskClass.E), (0.1501, RiskClass.E),
            (0.15, RiskClass.F), (0., RiskClass.F), (-1., RiskClass.F),
        ]
        for value, expected in cases:
            with self.subTest(IS_V=value):
                self.assertIs(get_ISV_risk_class(value), expected)

    def test_pam_class_boundaries(self):
        cases = [
            (0., RiskClass.Ap), (0.5, RiskClass.Ap), (0.5001, RiskClass.A), (1.0, RiskClass.A),
            (1.0001, RiskClass.B), (1.5, RiskClass.B), (1.5001, RiskClass.C), (2.5, RiskClass.C),
            (2.5001, RiskClass.D), (3.5, RiskClass.D), (3.5001, RiskClass.E), (4.5, RiskClass.E),
            (4.5001, RiskClass.F), (7.5, RiskClass.F), (7.5001, RiskClass.G), (100., RiskClass.G),
        ]
        for value, expected in cases:
            with self.subTest(PAM=value):
                self.assertIs(get_PAM_risk_class(value), expected)

    def test_overall_class_is_the_worse_of_the_two(self):
        self.assertIs(get_risk_class(1.2, 0.4), RiskClass.Ap)
        self.assertIs(get_risk_class(0.9, 3.0), RiskClass.D)        # PAM class D is worse than ISV class A
        self.assertIs(get_risk_class(0.2, 0.4), RiskClass.E)        # ISV class E is worse than PAM class A+
        self.assertIs(get_risk_class(0.1, 8.0), RiskClass.G)

    def test_risk_class_is_symmetric_in_which_index_governs(self):
        self.assertIs(get_risk_class(0.7, 2.0), RiskClass.C)        # PAM C vs ISV B -> C
        self.assertIs(get_risk_class(0.5, 1.2), RiskClass.C)        # ISV C vs PAM B -> C


class PerformanceGoldenTests(unittest.TestCase):

    def test_performance_values_match_golden(self):
        fx.assert_close(self, snapshots.performance_snapshot(), fx.load_golden('performance'), rtol=fx.RTOL_CLOSED_FORM)


if __name__ == '__main__':
    unittest.main()
