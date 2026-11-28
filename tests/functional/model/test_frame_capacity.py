"""
Tests of `FrameCapacity`: scaling by a count, summing curves and the dictionary form.

Added before the refactor as a regression net (commit 23d2015); changes since:
- `FrameCapacity` is imported from `src.capacity.results` (was `model.data_models`); checks unchanged.
"""
import unittest

import numpy as np

from src.capacity.results import FrameCapacity


def capacity(name='c', mass=10., disp=(0., 1., 2.), base_shear=(0., 10., 10.)) -> FrameCapacity:
    return FrameCapacity(name=name, mass=mass, disp=list(disp), base_shear=list(base_shear))


class FrameCapacityScalingTests(unittest.TestCase):

    def test_multiplication_scales_mass_and_base_shear_only(self):
        scaled = capacity() * 3
        self.assertEqual(scaled.mass, 30.)
        self.assertEqual(scaled.base_shear, [0., 30., 30.])
        self.assertEqual(scaled.disp, [0., 1., 2.])

    def test_multiplication_keeps_name_and_does_not_mutate_operand(self):
        original = capacity(name='x')
        scaled = original * 2
        self.assertEqual(scaled.name, 'x')
        self.assertEqual(original.base_shear, [0., 10., 10.])
        self.assertIsNot(scaled, original)

    def test_in_place_multiplication_rebinds_to_new_object(self):
        # main_multiframe uses `capacity_curve *= count`
        value = capacity()
        before = value
        value *= 2
        self.assertEqual(value.mass, 20.)
        self.assertEqual(before.mass, 10.)

    def test_multiplication_by_one_is_identity_on_values(self):
        value = capacity()
        scaled = value * 1
        self.assertEqual((scaled.mass, scaled.disp, scaled.base_shear), (value.mass, value.disp, value.base_shear))


class FrameCapacityAdditionTests(unittest.TestCase):

    def test_same_displacements_add_ordinates(self):
        total = capacity() + capacity(base_shear=(0., 5., 7.))
        self.assertEqual(total.disp, [0., 1., 2.])
        np.testing.assert_allclose(total.base_shear, [0., 15., 17.])

    def test_union_of_displacements_is_interpolated(self):
        # a: 0 -> 10 at d=1 -> flat 10 at d=2 ; b: linear 0 -> 20 over d in [0, 2]; b(1) = 10
        a = capacity()
        b = capacity(disp=(0., 2.), base_shear=(0., 20.))
        total = a + b
        self.assertEqual(total.disp, [0., 1., 2.])
        np.testing.assert_allclose(total.base_shear, [0., 20., 30.])

    def test_curve_drops_to_zero_beyond_its_last_point(self):
        # a ends at d=1, b ends at d=2: after a's end it contributes nothing
        a = capacity(disp=(0., 1.), base_shear=(0., 10.))
        b = capacity(disp=(0., 2.), base_shear=(0., 20.))
        total = a + b
        self.assertEqual(total.disp, [0., 1., 2.])
        np.testing.assert_allclose(total.base_shear, [0., 20., 20.])

    def test_displacements_are_sorted_and_deduplicated(self):
        total = capacity(disp=(0., 3.), base_shear=(0., 1.)) + capacity(disp=(0., 1., 3.), base_shear=(0., 1., 1.))
        self.assertEqual(total.disp, sorted(set(total.disp)))
        self.assertEqual(total.disp, [0., 1., 3.])

    def test_mass_is_summed(self):
        self.assertEqual((capacity(mass=10.) + capacity(mass=5.)).mass, 15.)

    def test_name_is_concatenated(self):
        self.assertEqual((capacity(name='a') + capacity(name='b')).name, 'a + b')

    def test_addition_is_commutative_in_values(self):
        a = capacity()
        b = capacity(disp=(0., 0.5, 3.), base_shear=(0., 4., 6.))
        ab, ba = a + b, b + a
        np.testing.assert_allclose(ab.base_shear, ba.base_shear)
        self.assertEqual(ab.disp, ba.disp)

    def test_scaling_distributes_over_addition(self):
        a = capacity()
        b = capacity(disp=(0., 0.5, 3.), base_shear=(0., 4., 6.))
        left = (a + b) * 2
        right = a * 2 + b * 2
        np.testing.assert_allclose(left.base_shear, right.base_shear)
        self.assertEqual(left.mass, right.mass)


class FrameCapacitySerialisationTests(unittest.TestCase):

    def test_to_dict_pairs_displacement_with_base_shear(self):
        data = capacity(name='n', mass=4.).to_dict()
        self.assertEqual(data['name'], 'n')
        self.assertEqual(data['mass'], 4.)
        self.assertEqual(data['curve'], [(0., 0.), (1., 10.), (2., 10.)])

    def test_to_dict_keys(self):
        self.assertEqual(set(capacity().to_dict()), {'name', 'mass', 'curve'})

    def test_to_dict_truncates_to_shorter_list(self):
        data = FrameCapacity(name='n', mass=1., disp=[0., 1., 2.], base_shear=[0., 5.]).to_dict()
        self.assertEqual(len(data['curve']), 2)


if __name__ == '__main__':
    unittest.main()
