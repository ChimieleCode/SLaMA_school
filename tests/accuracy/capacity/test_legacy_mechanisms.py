"""
Tests of the yielding and damaged mixed sidesway mechanisms: ordering of the capacities,
no loss for a negligible drift, and `ExhaustedCapacityError` for a large one.

New file, added during the refactor (not in the commit 23d2015 regression net):
- Covers the legacy mechanisms once they were ported: at 1a29efe they failed on the data model.
- The mechanisms are tagged `PendingDeprecationWarning`: one test per function checks the tag at runtime
  and the other tests silence it.
"""
import unittest
import warnings

from src.capacity import (
    ExhaustedCapacityError,
    damaged_mixed_sidesway,
    damaged_sidesway_sub_stiff,
    mixed_sidesway,
    mixed_sidesway_low_yielding,
    mixed_sidesway_sub_stiff,
)
from src.capacity.results import FrameCapacity
from tests.support import fixtures as fx


class LegacyMechanismTests(unittest.TestCase):
    """Experimental mechanisms ported to the current data model: structural sanity."""

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()
        cls.mixed = mixed_sidesway(cls.factory, cls.frame)

    def setUp(self):
        context = warnings.catch_warnings()
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        warnings.simplefilter('ignore', PendingDeprecationWarning)

    def test_legacy_mechanisms_warn_of_pending_deprecation(self):
        calls = (
            (mixed_sidesway_low_yielding, {}),
            (mixed_sidesway_sub_stiff, {}),
            (damaged_mixed_sidesway, {'drift': 1e-4}),
            (damaged_sidesway_sub_stiff, {'drift': 1e-4}),
        )
        for mechanism, kwargs in calls:
            with self.subTest(mechanism=mechanism.__name__):
                with self.assertWarns(PendingDeprecationWarning) as caught:
                    mechanism(self.factory, self.frame, **kwargs)
                self.assertIn('Pending deprecation', str(caught.warning))

    def assert_valid_curve(self, capacity):
        self.assertIsInstance(capacity, FrameCapacity)
        self.assertEqual(len(capacity.disp), len(capacity.base_shear))
        self.assertGreater(capacity.disp[0], 0.)
        self.assertLessEqual(capacity.disp[0], capacity.disp[-1])
        self.assertTrue(all(shear > 0. for shear in capacity.base_shear))

    def test_yielding_variants_reach_the_mixed_ultimate_shear(self):
        for mechanism in (mixed_sidesway_low_yielding, mixed_sidesway_sub_stiff):
            with self.subTest(mechanism=mechanism.__name__):
                capacity = mechanism(self.factory, self.frame)
                self.assert_valid_curve(capacity)
                self.assertAlmostEqual(capacity.base_shear[-1], self.mixed.base_shear[-1], places=9)
                self.assertLessEqual(capacity.base_shear[0], capacity.base_shear[-1])
                self.assertAlmostEqual(capacity.disp[-1], self.mixed.disp[-1], places=12)

    def test_damaged_variants_lose_nothing_for_a_negligible_drift(self):
        capacity = damaged_mixed_sidesway(self.factory, self.frame, drift=1e-4)
        self.assert_valid_curve(capacity)
        self.assertAlmostEqual(capacity.base_shear[-1], self.mixed.base_shear[-1], places=9)
        stiff = damaged_sidesway_sub_stiff(self.factory, self.frame, drift=1e-4)
        self.assertAlmostEqual(
            stiff.base_shear[-1], mixed_sidesway_sub_stiff(self.factory, self.frame).base_shear[-1],
            places=9
        )

    def test_damage_does_not_increase_capacity(self):
        for mechanism in (damaged_mixed_sidesway, damaged_sidesway_sub_stiff):
            with self.subTest(mechanism=mechanism.__name__):
                capacity = mechanism(self.factory, self.frame, drift=0.01)
                self.assert_valid_curve(capacity)
                self.assertLessEqual(capacity.base_shear[-1], self.mixed.base_shear[-1] + 1e-9)
                self.assertLessEqual(capacity.disp[-1], self.mixed.disp[-1] + 1e-12)

    def test_large_damage_exhausts_the_residual_capacity(self):
        for mechanism in (damaged_mixed_sidesway, damaged_sidesway_sub_stiff):
            with self.subTest(mechanism=mechanism.__name__):
                with self.assertRaises(ExhaustedCapacityError) as raised:
                    mechanism(self.factory, self.frame, drift=0.05)
                error = raised.exception
                self.assertIsInstance(error, ValueError)
                self.assertEqual(error.drift, 0.05)
                self.assertGreater(error.yielding_rotation, error.ultimate_rotation)
                self.assertIn('0.05', str(error))
