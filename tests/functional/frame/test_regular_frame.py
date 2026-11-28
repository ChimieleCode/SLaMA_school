import unittest

import numpy as np

from src.frame.graph import NodeNotFoundError
from src.frame.regular_frame import RegularFrame, delta_axial_ratios
from tests.support import fixtures as fx


class SmallFrameGeometryTests(unittest.TestCase):
    """Hand-checkable frame: 3 verticals (L = 0, 4, 8 m), 2 floors (H = 3, 6 m)."""

    @classmethod
    def setUpClass(cls):
        cls.frame, _, _ = fx.build_small_model()

    def test_counts(self):
        self.assertEqual(self.frame.verticals, 3)
        self.assertEqual(self.frame.spans, 2)
        self.assertEqual(self.frame.floors, 2)
        self.assertEqual(self.frame.get_node_count(), 9)

    def test_node_id_is_floor_times_verticals_plus_vertical(self):
        self.assertEqual(self.frame.get_node_id(floor=0, vertical=0), 0)
        self.assertEqual(self.frame.get_node_id(floor=1, vertical=2), 5)
        self.assertEqual(self.frame.get_node_id(floor=2, vertical=1), 7)

    def test_node_floor_vertical_and_position_invert_node_id(self):
        for floor in range(3):
            for vertical in range(3):
                node = self.frame.get_node_id(floor, vertical)
                self.assertEqual(self.frame.get_node_floor(node), floor)
                self.assertEqual(self.frame.get_node_vertical(node), vertical)
                self.assertEqual(self.frame.get_node_position(node), (vertical, floor))

    def test_node_coordinates(self):
        self.assertEqual(self.frame.get_node_coordinates(0), (0., 0.))
        self.assertEqual(self.frame.get_node_coordinates(4), (4., 3.))
        self.assertEqual(self.frame.get_node_coordinates(8), (8., 6.))

    def test_interstorey_heights(self):
        self.assertEqual(self.frame.get_interstorey_height(0), 3.)
        self.assertEqual(self.frame.get_interstorey_height(1), 3.)

    def test_span_lengths(self):
        self.assertEqual(self.frame.get_span_length(0), 4.)
        self.assertEqual(self.frame.get_span_length(1), 4.)

    def test_floor_height_is_absolute(self):
        self.assertEqual(self.frame.get_floor_height(1), 3.)
        self.assertEqual(self.frame.get_floor_height(2), 6.)

    def test_heights_and_lengths_accessors(self):
        self.assertEqual(self.frame.get_heights(), [3., 6.])
        self.assertEqual(self.frame.get_lengths(), [0., 4., 8.])

    def test_invalid_queries_raise(self):
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_node_id(floor=3, vertical=0)
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_node_id(floor=0, vertical=3)
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_node_id(floor=-1, vertical=0)
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_node_floor(99)
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_node_vertical(99)
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_node_position(99)
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_node_coordinates(99)
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_span_length(2)
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_floor_height(0)
        with self.assertRaises(NodeNotFoundError):
            self.frame.get_interstorey_height(-1)

    def test_string_representation_reports_geometry(self):
        text = str(self.frame)
        self.assertIn('verticals   : 3', text)
        self.assertIn('floors      : 2', text)


class SmallFrameMechanicsTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.frame, _, _ = fx.build_small_model()

    def test_floor_force_distribution_follows_ntc2018_7_3_3_2(self):
        # m*h = 200*3 and 100*6 -> equal -> 0.5 / 0.5
        self.assertEqual(self.frame.floor_forces_distribution, [0.5, 0.5])

    def test_distribution_sums_to_one_for_unequal_masses(self):
        frame, _, _ = fx.build_small_model(frame_overrides={'m': [300., 120.]})
        self.assertAlmostEqual(sum(frame.floor_forces_distribution), 1., places=12)
        # 300*3 = 900, 120*6 = 720 -> 900/1620 and 720/1620
        self.assertAlmostEqual(frame.floor_forces_distribution[0], 900. / 1620., places=12)

    def test_effective_height_is_force_weighted_height(self):
        self.assertAlmostEqual(self.frame.forces_effective_height, 0.5 * 3. + 0.5 * 6., places=12)

    def test_effective_mass(self):
        # (sum m_i * i)^2 / sum m_i * i^2 with i = 1, 2 -> 400^2 / 600
        self.assertAlmostEqual(self.frame.get_effective_mass(), 400. ** 2 / 600., places=10)

    def test_axial_is_sum_of_loads_along_the_vertical(self):
        self.assertEqual(self.frame.get_axial(0), 200.)
        self.assertEqual(self.frame.get_axial(1), 400.)
        self.assertEqual(self.frame.get_axial(2), 200.)
        self.assertEqual(self.frame.get_axial(3), 200.)
        self.assertEqual(self.frame.get_axial(6), 100.)

    def test_delta_axial_of_external_nodes_first_floor(self):
        # Gentile PhD A.19-A.22 with F = 2 floors, 3 verticals: 0.5 * (5/6)/1 * 3.5 = 35/24
        self.assertAlmostEqual(self.frame.get_delta_axial(3), 35. / 24., places=12)
        self.assertAlmostEqual(self.frame.get_delta_axial(5), -35. / 24., places=12)

    def test_delta_axial_of_external_nodes_second_floor(self):
        # lambda_1 = 2/3, lambda_2 = 1/6 * ((30 - 2*1*3)/6 - 1*(6 - 2)/2) = 1/3 -> 0.5 * (1/2) * 3.5 = 7/8
        self.assertAlmostEqual(self.frame.get_delta_axial(6), 7. / 8., places=12)
        self.assertAlmostEqual(self.frame.get_delta_axial(8), -7. / 8., places=12)

    def test_delta_axial_of_internal_nodes_is_zero(self):
        self.assertEqual(self.frame.get_delta_axial(4), 0)
        self.assertEqual(self.frame.get_delta_axial(7), 0)

    def test_delta_axial_is_antisymmetric_between_the_two_sides(self):
        for floor in (1, 2):
            left = self.frame.get_delta_axial(self.frame.get_node_id(floor, 0))
            right = self.frame.get_delta_axial(self.frame.get_node_id(floor, 2))
            self.assertAlmostEqual(left, -right, places=12)

    def test_delta_axial_scales_with_inverse_frame_width(self):
        # Doubling every length halves delta_axial (formula has a 1/L_total factor); shear ratio unchanged
        wide, _, _ = fx.build_small_model(frame_overrides={'L': [0., 8., 16.]})
        self.assertAlmostEqual(wide.get_delta_axial(3), self.frame.get_delta_axial(3) / 2., places=12)

    def test_delta_axial_of_wider_frame_uses_shear_demand_ratio(self):
        # (3*verticals - 2)/2 grows with the number of verticals: 4 verticals -> 5
        four = RegularFrame(
            node_count=12, lengths=[0., 4., 8., 12.], heights=[3., 6.], masses=[200., 100.], loads=[0.] * 12
        )
        three = self.frame
        ratio = (four.get_delta_axial(4) * 12.) / (three.get_delta_axial(3) * 8.)
        self.assertAlmostEqual(ratio, 5. / 3.5, places=12)


class LegacyDeltaAxialRatioTests(unittest.TestCase):
    """The pre-Gentile ratios are kept in the code base; their values are frozen here."""

    @classmethod
    def setUpClass(cls):
        cls.frame, _, _ = fx.build_small_model()

    def test_private_ratios_have_upwind_and_downwind_entries_per_floor(self):
        ratios = self.frame._delta_axial_ratios
        self.assertEqual(set(ratios), {'upwind', 'downwind'})
        self.assertEqual(len(ratios['upwind']), 2)
        self.assertEqual(len(ratios['downwind']), 2)

    def test_module_level_function_returns_same_shape(self):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            ratios = delta_axial_ratios(self.frame)
        self.assertEqual(set(ratios), {'upwind', 'downwind'})
        self.assertTrue(np.all(np.isfinite(ratios['upwind'])))


if __name__ == '__main__':
    unittest.main()
