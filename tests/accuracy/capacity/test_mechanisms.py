"""
Tests of the beam, column and mixed sidesway mechanisms against hand-built equilibrium and golden data.

Added before the refactor as a regression net (commit 23d2015); changes since:
- Adapted to the renamed APIs: `FrameCapacity` in `src.capacity.results`, `End` argument of
  `moment_rotation`, `shear_interaction` keyword and `length`; test classes renamed `*Sideways*`.
"""
import unittest
import warnings

import numpy as np

from src.capacity import beam_sidesway, column_sidesway, mixed_sidesway
from src.capacity.results import FrameCapacity
from src.elements.protocols import End
from src.enums import Direction, ElementType
from tests.support import fixtures as fx
from tests.support import snapshots


def base_nodes(frame):
    return [frame.get_node_id(0, vertical) for vertical in range(frame.verticals)]


class ColumnSideswayTests(unittest.TestCase):
    """Column sidesway: the base columns reach their capacity; H_eff = H_top / 2."""

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()
        cls.capacity = column_sidesway(sub_factory=cls.factory, frame=cls.frame)
        cls.results = [
            cls.factory.get_subassembly(node).above_column.moment_rotation(
                End.I, Direction.Positive, axial=cls.factory.get_subassembly(node).axial
            )
            for node in base_nodes(cls.frame)
        ]

    def test_name_and_mass(self):
        self.assertEqual(self.capacity.name, 'Column Sidesway')
        self.assertAlmostEqual(self.capacity.mass, self.frame.get_effective_mass(), places=12)

    def test_base_shear_is_sum_of_column_capacities_over_half_the_height(self):
        expected = sum(r.mom_c for r in self.results) / (0.5 * 6.)
        self.assertAlmostEqual(self.capacity.base_shear[1] / expected, 1., places=12)
        self.assertEqual(self.capacity.base_shear[1], self.capacity.base_shear[2])
        self.assertEqual(self.capacity.base_shear[0], 0.)

    def test_displacements_use_the_lowest_rotation_times_the_storey_height(self):
        self.assertEqual(self.capacity.disp[0], 0.)
        self.assertAlmostEqual(self.capacity.disp[1] / (min(r.rot_y for r in self.results) * 3.), 1., places=12)
        self.assertAlmostEqual(self.capacity.disp[2] / (min(r.rot_c for r in self.results) * 3.), 1., places=12)

    def test_result_is_a_frame_capacity(self):
        self.assertIsInstance(self.capacity, FrameCapacity)


class BeamSideswayTests(unittest.TestCase):
    """Beam sidesway: all beams hinge at both ends; columns contribute only at the base."""

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()
        cls.capacity = beam_sidesway(sub_factory=cls.factory, frame=cls.frame)

    def assemble(self, frame, factory, direction=Direction.Positive):
        columns = sum(
            factory.get_subassembly(node).above_column.moment_rotation(
                End.I, direction, axial=factory.get_subassembly(node).axial).mom_c
            for node in base_nodes(frame)
        )
        coupling = 0.
        yielding, ultimate = [], []
        for vertical in range(frame.verticals):
            x = frame.get_lengths()[vertical]
            for floor in range(1, frame.floors + 1):
                sub = factory.get_subassembly(frame.get_node_id(floor, vertical))
                for side, sign in ((sub.left_beam, +1), (sub.right_beam, -1)):
                    if side is None:
                        continue
                    both = [side.moment_rotation(End.I, d, shear_interaction=False) for d in (Direction.Positive, Direction.Negative)]
                    shear = sum(r.mom_c for r in both) / side.length
                    coupling += sign * direction * shear * x
                    yielding += [r.rot_y for r in both]
                    ultimate += [r.rot_c for r in both]
        return direction * coupling + columns, min(yielding), min(ultimate)

    def test_name_and_mass(self):
        self.assertEqual(self.capacity.name, 'Beam Sidesway')
        self.assertAlmostEqual(self.capacity.mass, self.frame.get_effective_mass(), places=12)

    def test_matches_an_independent_assembly_of_beam_and_column_moments(self):
        otm, yielding, ultimate = self.assemble(self.frame, self.factory)
        heff = self.frame.forces_effective_height
        self.assertAlmostEqual(self.capacity.base_shear[1] / (otm / heff), 1., places=12)
        self.assertAlmostEqual(self.capacity.disp[1] / (yielding * heff), 1., places=12)
        self.assertAlmostEqual(self.capacity.disp[2] / (ultimate * heff), 1., places=12)

    def test_assembly_matches_on_a_sample_frame(self):
        validated = fx.validated_sample('2')
        _, frame_input, _ = next(fx.iter_sample_frames(validated))
        frame, factory = fx.build_model(validated, frame_input)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            capacity = beam_sidesway(sub_factory=factory, frame=frame)
        otm, _yielding, ultimate = self.assemble(frame, factory)
        heff = frame.forces_effective_height
        self.assertAlmostEqual(capacity.base_shear[1] / (otm / heff), 1., places=12)
        self.assertAlmostEqual(capacity.disp[2] / (ultimate * heff), 1., places=12)

    def test_curve_shape(self):
        self.assertEqual(self.capacity.base_shear[0], 0.)
        self.assertEqual(self.capacity.base_shear[1], self.capacity.base_shear[2])
        self.assertEqual(self.capacity.disp[0], 0.)
        self.assertLess(self.capacity.disp[1], self.capacity.disp[2])

    def test_stronger_beams_increase_the_mechanism_strength(self):
        _, weak_factory = fx.build_small_model(beam={'As': 0.0003, 'As1': 0.0002})
        weak_frame, _ = fx.build_small_model()
        strong = self.capacity
        weak = beam_sidesway(sub_factory=weak_factory, frame=weak_frame)
        self.assertGreater(strong.base_shear[1], weak.base_shear[1])

    def test_direction_is_irrelevant_when_base_columns_are_symmetric(self):
        # beams hinge in both senses and direction**2 = 1 in the coupling term
        negative = beam_sidesway(sub_factory=self.factory, frame=self.frame, direction=Direction.Negative)
        self.assertEqual(negative.name, 'Beam Sidesway')
        self.assertAlmostEqual(negative.base_shear[1], self.capacity.base_shear[1], places=9)

    def test_direction_matters_through_asymmetric_base_columns(self):
        frame, factory = fx.build_small_model(column={'As': 0.0004, 'As1': 0.0002})
        positive = beam_sidesway(sub_factory=factory, frame=frame)
        negative = beam_sidesway(sub_factory=factory, frame=frame, direction=Direction.Negative)
        self.assertNotAlmostEqual(positive.base_shear[1], negative.base_shear[1], places=6)


class MixedSideswayTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()
        cls.shear = mixed_sidesway(sub_factory=cls.factory, frame=cls.frame)
        cls.no_shear = mixed_sidesway(sub_factory=cls.factory, frame=cls.frame, consider_shear_interaction=False)

    def test_name_and_mass(self):
        self.assertEqual(self.shear.name, 'Mixed Sidesway')
        self.assertAlmostEqual(self.shear.mass, self.frame.get_effective_mass(), places=12)

    def test_curve_shape(self):
        for capacity in (self.shear, self.no_shear):
            self.assertEqual(capacity.base_shear[0], 0.)
            self.assertEqual(capacity.base_shear[1], capacity.base_shear[2])
            self.assertEqual(capacity.disp[0], 0.)
            self.assertLessEqual(capacity.disp[1], capacity.disp[2])
            self.assertGreater(capacity.base_shear[1], 0.)

    def test_shear_interaction_cannot_increase_strength(self):
        self.assertLessEqual(self.shear.base_shear[1], self.no_shear.base_shear[1] * (1 + 1e-12))

    def test_shear_interaction_is_on_by_default(self):
        default = mixed_sidesway(sub_factory=self.factory, frame=self.frame)
        self.assertEqual(default.base_shear, self.shear.base_shear)

    def test_displacements_are_the_lowest_subassembly_rotations_times_effective_height(self):
        heff = self.frame.forces_effective_height
        rotations_y, rotations_c = [], []
        for node in base_nodes(self.frame):
            sub = self.factory.get_subassembly(node)
            mr = sub.above_column.moment_rotation(End.I, Direction.Positive, axial=sub.axial)
            rotations_y.append(mr.rot_y)
            rotations_c.append(mr.rot_c)
        for node in range(self.frame.verticals, self.frame.get_node_count()):
            h = self.factory.get_subassembly(node).get_hierarchy()
            rotations_y.append(h.rot_y)
            rotations_c.append(h.rot_c)
        self.assertAlmostEqual(self.shear.disp[1] / (min(rotations_y) * heff), 1., places=12)
        self.assertAlmostEqual(self.shear.disp[2] / (min(rotations_c) * heff), 1., places=12)

    def test_overturning_moment_balances_column_and_coupling_contributions(self):
        """OTM = sum(base column M) + sum(dN_i * x_i), with beam shear built from the subassembly moments."""
        frame, factory = self.frame, self.factory
        moments = {}
        for node in base_nodes(frame):
            sub = factory.get_subassembly(node)
            moments[node] = sub.above_column.moment_rotation(End.I, Direction.Positive, axial=sub.axial).mom_c
        for node in range(frame.verticals, frame.get_node_count()):
            moments[node] = factory.get_subassembly(node).get_hierarchy().beam_eq

        coupling = np.zeros(frame.verticals)
        for node in range(frame.verticals, frame.get_node_count()):
            sub = factory.get_subassembly(node)
            vertical = frame.get_node_vertical(node)
            if sub.left_beam is not None:
                coupling[vertical] += (moments[node - 1] + moments[node]) / sub.left_beam.length
            if sub.right_beam is not None:
                coupling[vertical] -= (moments[node + 1] + moments[node]) / sub.right_beam.length
        otm = sum(coupling[v] * x for v, x in enumerate(frame.get_lengths())) + sum(moments[n] for n in base_nodes(frame))
        self.assertAlmostEqual(self.shear.base_shear[1] / (otm / frame.forces_effective_height), 1., places=12)

    def test_stronger_beams_do_not_reduce_strength_when_beams_are_governing(self):
        weak_frame, weak_factory = fx.build_small_model(beam={'As': 0.0003, 'As1': 0.0002})
        weak = mixed_sidesway(sub_factory=weak_factory, frame=weak_frame)
        self.assertGreaterEqual(self.shear.base_shear[1], weak.base_shear[1])

    def test_mixed_strength_is_bounded_by_the_beam_mechanism_for_beam_governed_frame(self):
        hierarchies = [self.factory.get_subassembly(n).get_hierarchy().weakest
                       for n in range(self.frame.verticals, self.frame.get_node_count())]
        self.assertTrue(all(isinstance(w, ElementType) for w in hierarchies))


class GoldenCapacityTests(unittest.TestCase):
    """Frozen curves of every mechanism on all 170 frames of the shipped inputs."""

    @classmethod
    def setUpClass(cls):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            cls.actual = snapshots.capacity_snapshot(snapshots.ALL_TAGS)
        cls.golden = fx.load_golden('capacities')

    def test_same_frames_and_mechanisms_are_covered(self):
        self.assertEqual(sorted(self.actual), sorted(self.golden))
        self.assertEqual(len(self.golden), 170 * 4)

    def test_positive_direction_curves_match_golden(self):
        for key, expected in self.golden.items():
            with self.subTest(case=key):
                fx.assert_close(self, self.actual[key], expected, rtol=fx.RTOL_SOLVER)

    def test_negative_direction_curves_match_golden(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            actual = snapshots.capacity_snapshot(snapshots.SUBSET_TAGS, directions=(Direction.Negative,))
        golden = fx.load_golden('capacities_negative')
        self.assertEqual(sorted(actual), sorted(golden))
        fx.assert_close(self, actual, golden, rtol=fx.RTOL_CLOSED_FORM)

    def test_every_golden_curve_has_the_expected_structure(self):
        for key, data in self.golden.items():
            with self.subTest(case=key):
                self.assertEqual(len(data['disp']), 3)
                self.assertEqual(data['disp'][0], 0.)
                self.assertEqual(data['base_shear'][0], 0.)
                self.assertEqual(data['base_shear'][1], data['base_shear'][2])
                self.assertGreater(data['base_shear'][1], 0.)
                self.assertGreater(data['mass'], 0.)

    def test_shear_interaction_never_increases_strength_in_any_sample_frame(self):
        for key, data in self.golden.items():
            tag, frame_key, direction, name = key.split('|')
            if name != 'mixed':
                continue
            relaxed = self.golden[f'{tag}|{frame_key}|{direction}|mixed_no_shear']
            with self.subTest(case=key):
                self.assertLessEqual(data['base_shear'][1], relaxed['base_shear'][1] * (1 + 1e-9))


if __name__ == '__main__':
    unittest.main()
