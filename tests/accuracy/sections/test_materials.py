"""
Tests of the steel and concrete material objects.

Added before the refactor as a regression net (commit 23d2015); changes since:
- Imports from `src.materials`; new test of the exact yield strain and of equal steels as cache keys.
"""
import dataclasses
import unittest

from src.materials.concrete import Concrete
from src.materials.steel import Steel


class SteelTests(unittest.TestCase):

    def test_yield_strain_is_fy_over_E(self):
        steel = Steel(name='s', fy=466000., fu=650000., E=210000000., epsilon_u=0.14)
        self.assertAlmostEqual(steel.epsilon_y, 466000. / 210000000., places=15)

    def test_yield_strain_is_exact_and_equal_steels_share_a_cache_key(self):
        make = lambda: Steel(name='s', fy=466000., fu=650000., E=210000000., epsilon_u=0.14)
        self.assertEqual(make().epsilon_y, 466000. / 210000000.)
        self.assertEqual({make(): 1}[make()], 1)

    def test_yield_strain_of_b450c(self):
        steel = Steel(name='B450C', fy=450000., fu=540000., E=200000000., epsilon_u=0.075)
        self.assertAlmostEqual(steel.epsilon_y, 0.00225, places=15)

    def test_steel_is_immutable(self):
        steel = Steel(name='s', fy=1., fu=2., E=3., epsilon_u=0.1)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            steel.fy = 5.

    def test_equal_steels_hash_equal(self):
        a = Steel(name='s', fy=1., fu=2., E=3., epsilon_u=0.1)
        b = Steel(name='s', fy=1., fu=2., E=3., epsilon_u=0.1)
        self.assertEqual(a, b)
        self.assertEqual(hash(a), hash(b))


class ConcreteTests(unittest.TestCase):

    def test_fields_are_stored(self):
        concrete = Concrete(name='C25', fc=25000., E=2.896e7, epsilon_0=0.0007, epsilon_u=0.0035)
        self.assertEqual((concrete.fc, concrete.E, concrete.epsilon_0, concrete.epsilon_u),
                         (25000., 2.896e7, 0.0007, 0.0035))

    def test_concrete_is_immutable(self):
        concrete = Concrete(name='C', fc=1., E=2., epsilon_0=0.1, epsilon_u=0.2)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            concrete.fc = 5.

    def test_equal_concretes_hash_equal(self):
        a = Concrete(name='C', fc=1., E=2., epsilon_0=0.1, epsilon_u=0.2)
        b = Concrete(name='C', fc=1., E=2., epsilon_0=0.1, epsilon_u=0.2)
        self.assertEqual(hash(a), hash(b))


if __name__ == '__main__':
    unittest.main()
