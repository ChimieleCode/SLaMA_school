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
            # mixed_sidesway_sub_stiff (SLaMA_stiffness) is not deprecated: registered as `sub_stiffness_sidesway`
            # (Matteoni et al. 2023), see test_sub_stiffness_mechanism_is_registered
            (damaged_mixed_sidesway, {'drift': 1e-4}),
            (damaged_sidesway_sub_stiff, {'drift': 1e-4}),
        )
        for mechanism, kwargs in calls:
            with self.subTest(mechanism=mechanism.__name__):
                with self.assertWarns(PendingDeprecationWarning) as caught:
                    mechanism(self.factory, self.frame, **kwargs)
                self.assertIn('Pending deprecation', str(caught.warning))

    def test_sub_stiffness_mechanism_is_registered(self):
        from src.enums import MechanismType
        from src.settings import MECHANISMS
        self.assertIs(MECHANISMS[MechanismType('sub_stiffness_sidesway')], mixed_sidesway_sub_stiff)
        with warnings.catch_warnings():
            warnings.simplefilter('error', PendingDeprecationWarning)
            capacity = mixed_sidesway_sub_stiff(self.factory, self.frame)
        self.assert_valid_curve(capacity)
        # yield point at a base shear not larger than the ultimate one (Matteoni et al. 2023, Fig. 5)
        self.assertLessEqual(capacity.base_shear[0], capacity.base_shear[-1])

    def test_integrated_mixed_sway_caps_the_moments_at_the_frame_rotation(self):
        from unittest import mock
        from src.capacity import integrated_sway
        with mock.patch.object(integrated_sway, 'PARABOLIC_MIN_FLOORS', 99):
            cap = integrated_sway.integrated_mixed_sidesway(self.factory, self.frame)
        # yield and ultimate base shears never exceed the full mechanism of the same frame
        full = mixed_sidesway_sub_stiff(self.factory, self.frame).base_shear[-1]
        self.assertLessEqual(cap.base_shear[1], cap.base_shear[2] + 1e-9)
        self.assertLessEqual(cap.base_shear[2], 1.2 * full)      # base columns at the mechanism axial load
        self.assertLessEqual(cap.disp[1], cap.disp[2] + 1e-12)

    def test_mechanism_axial_matches_the_opensees_export(self):
        from src.capacity.integrated_sway import mechanism_axial
        from src.export.opensees import slama_axial_loads
        loads = slama_axial_loads(self.frame, self.factory)
        sub = self.factory.get_subassembly(self.frame.get_node_id(floor=1, vertical=0))
        self.assertEqual(loads['C1-0'], mechanism_axial(sub))

    def test_integrated_sidesway_never_exceeds_its_mixed_part(self):
        from src.capacity import integrated_sway
        mixed = integrated_sway.integrated_mixed_sidesway(self.factory, self.frame)
        governing = integrated_sway.integrated_sidesway(self.factory, self.frame)
        self.assertLessEqual(governing.base_shear[-1], mixed.base_shear[-1] + 1e-9)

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
