"""
Tests of the damage modification factors of joints and elements (Di Ludovico et al. 2013).

Added before the refactor as a regression net (commit 23d2015); changes since:
- `ElementType` is imported from `src.enums` (was `model.enums`); the checks are unchanged.
"""
import itertools
import unittest

import numpy as np

from src.capacity.damaged_slama import (
    MOD_FACTORS_PLAIN_BARS,
    element_mod_factors,
    joint_mod_factors,
)
from src.enums import ElementType


class JointModificationFactorTests(unittest.TestCase):
    """Only the stiffness of a joint degrades: K = 1 / mu for mu > 1."""

    def test_undamaged_joint(self):
        for ductility in (0.2, 1.0):
            with self.subTest(ductility=ductility):
                self.assertEqual(joint_mod_factors(ductility), {'K': 1, 'Q': 1, 'res': 0})

    def test_stiffness_reduction_is_inverse_ductility(self):
        for ductility in (1.5, 2., 4., 10.):
            with self.subTest(ductility=ductility):
                factors = joint_mod_factors(ductility)
                self.assertAlmostEqual(factors['K'], 1. / ductility, places=12)
                self.assertEqual((factors['Q'], factors['res']), (1, 0))


class ElementModificationFactorTests(unittest.TestCase):
    """Di Ludovico et al. 2013: K (eq. 13-14), Q (eq. 22-23) and residual drift (eq. 29-30)."""

    def test_elements_below_the_damage_threshold_are_unchanged(self):
        self.assertEqual(element_mod_factors(0.5), {'K': 1, 'Q': 1, 'res': 0})
        self.assertEqual(element_mod_factors(0.9), {'K': 1, 'Q': 1, 'res': 0})

    def test_stiffness_factor(self):
        # K = 1 - (1.07 - 0.98 mu^-0.8)
        for ductility in (1., 2., 3., 8.):
            with self.subTest(ductility=ductility):
                self.assertAlmostEqual(element_mod_factors(ductility)['K'], 1. - (1.07 - 0.98 * ductility ** -0.8), places=12)

    def test_stiffness_factor_at_unit_ductility(self):
        self.assertAlmostEqual(element_mod_factors(1.)['K'], 0.91, places=12)

    def test_strength_factor_only_degrades_beyond_ductility_four(self):
        self.assertEqual(element_mod_factors(4.)['Q'], 1)
        self.assertAlmostEqual(element_mod_factors(6.)['Q'], 1. - 0.03 * 2., places=12)
        self.assertAlmostEqual(element_mod_factors(10.)['Q'], 0.82, places=12)

    def test_residual_drift_only_appears_beyond_ductility_two(self):
        self.assertEqual(element_mod_factors(2.)['res'], 0)
        # res = 0.007 x^2 + 0.3 x with x = mu - 2
        self.assertAlmostEqual(element_mod_factors(3.)['res'], 0.007 + 0.3, places=12)
        self.assertAlmostEqual(element_mod_factors(6.)['res'], 0.007 * 16 + 0.3 * 4, places=12)

    def test_stiffness_decreases_monotonically_with_ductility(self):
        values = [element_mod_factors(float(d))['K'] for d in np.linspace(1., 12., 40)]
        self.assertTrue(all(a >= b for a, b in itertools.pairwise(values)))


class ModificationFactorTableTests(unittest.TestCase):

    def test_every_element_type_that_can_govern_has_a_rule(self):
        for element in (ElementType.Joint, ElementType.Beam, ElementType.LeftBeam, ElementType.RightBeam,
                        ElementType.Column, ElementType.AboveColumn, ElementType.BelowColumn):
            with self.subTest(element=element):
                self.assertIn(element, MOD_FACTORS_PLAIN_BARS)

    def test_joint_uses_the_joint_rule_and_everything_else_the_element_rule(self):
        self.assertIs(MOD_FACTORS_PLAIN_BARS[ElementType.Joint], joint_mod_factors)
        for element, rule in MOD_FACTORS_PLAIN_BARS.items():
            if element is not ElementType.Joint:
                self.assertIs(rule, element_mod_factors)


if __name__ == '__main__':
    unittest.main()
