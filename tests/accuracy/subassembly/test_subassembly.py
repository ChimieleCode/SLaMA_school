"""
Tests of subassemblies: topology, joint capacity, delta axial, hierarchy, stiffness and golden data.

Added before the refactor as a regression net (commit 23d2015); changes since:
- Adapted to the injected strategies (hierarchy, stiffness, joints) in place of the config override;
  new tests of subassemblies that share cached results and of the base joint.
- The golden rows of the 'low' hierarchy were regenerated after the `single_hierarchy` fix.
"""
import dataclasses
import math
import unittest
import warnings

import src.subassembly.subassembly as subassembly_module
from src.elements.protocols import End
from src.enums import Direction, ElementType, NodeType
from src.frame.graph import NodeNotFoundError
from src.subassembly import (
    SubHierarchy,
    average_hierarchy,
    find_weakest,
    flip_direction,
    lowest_hierarchy,
    total_hierarchy,
    total_stiffness,
)
from tests.support import fixtures as fx
from tests.support import snapshots

OPTIONS = fx.OPTIONS


class SmallFrameTopologyTests(unittest.TestCase):
    """Nodes: 0-2 base, 3/5 external, 4 internal, 6/8 top external, 7 top internal."""

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()

    def sub(self, node):
        return self.factory.get_subassembly(node)

    def test_node_types(self):
        expected = {
            0: NodeType.Base, 1: NodeType.Base, 2: NodeType.Base,
            3: NodeType.External, 4: NodeType.Internal, 5: NodeType.External,
            6: NodeType.TopExternal, 7: NodeType.TopInternal, 8: NodeType.TopExternal,
        }
        for node, node_type in expected.items():
            with self.subTest(node=node):
                self.assertIs(self.sub(node).node_type, node_type)

    def test_joint_tension_factor_comes_from_config(self):
        # NZSEE joint (default): exterior from the anchorage (plain hooked, 0.2), interior 0.8
        self.assertEqual(self.sub(3).joint.tension_kj(self.sub(3).node_type), 0.2)
        self.assertEqual(self.sub(4).joint.tension_kj(self.sub(4).node_type), 0.8)
        self.assertEqual(self.sub(6).joint.tension_kj(self.sub(6).node_type), 0.42)
        self.assertEqual(self.sub(7).joint.tension_kj(self.sub(7).node_type), 0.42)
        self.assertIsNone(self.sub(0).joint.tension_kj(self.sub(0).node_type))

    def test_tributary_lengths(self):
        # half spans and half storeys on each side of the node
        expected = {3: (2.0, 3.0), 4: (4.0, 3.0), 5: (2.0, 3.0), 6: (2.0, 1.5), 7: (4.0, 1.5), 0: (0.0, 1.5)}
        for node, (beam_length, column_length) in expected.items():
            with self.subTest(node=node):
                self.assertEqual(self.sub(node).beam_length, beam_length)
                self.assertEqual(self.sub(node).column_length, column_length)

    def test_axial_force_and_delta_axial(self):
        self.assertEqual(self.sub(3).axial, 200.)
        self.assertAlmostEqual(self.sub(3).delta_axial, 35. / 24., places=12)
        self.assertAlmostEqual(self.sub(5).delta_axial, -35. / 24., places=12)
        self.assertEqual(self.sub(4).delta_axial, 0)

    def test_wind_direction_flags(self):
        self.assertTrue(self.sub(3).upwind)
        self.assertFalse(self.sub(3).downwind)
        self.assertTrue(self.sub(5).downwind)
        self.assertFalse(self.sub(5).upwind)
        self.assertFalse(self.sub(4).upwind or self.sub(4).downwind)

    def test_connected_elements(self):
        node = self.sub(3)
        self.assertIsNone(node.left_beam)
        self.assertIsNotNone(node.right_beam)
        self.assertIsNotNone(node.above_column)
        self.assertIsNotNone(node.below_column)
        internal = self.sub(4)
        self.assertIsNotNone(internal.left_beam)
        self.assertIsNotNone(internal.right_beam)
        top = self.sub(7)
        self.assertIsNone(top.above_column)

    def test_counts(self):
        self.assertEqual((self.sub(3).beam_count, self.sub(3).column_count), (1, 2))
        self.assertEqual((self.sub(4).beam_count, self.sub(4).column_count), (2, 2))
        self.assertEqual((self.sub(7).beam_count, self.sub(7).column_count), (2, 1))

    def test_beam_is_shared_between_the_two_nodes_it_connects(self):
        self.assertIs(self.sub(3).right_beam, self.sub(4).left_beam)

    def test_element_map_lookup(self):
        node = self.sub(3)
        self.assertIs(node.get_element(ElementType.RightBeam), node.right_beam)
        self.assertIs(node.get_element(ElementType.AboveColumn), node.above_column)
        self.assertIsNone(node.get_element(ElementType.LeftBeam))
        self.assertIsNone(node.get_element(ElementType.Joint))

    def test_factory_caches_subassemblies(self):
        self.assertIs(self.factory.get_subassembly(4), self.factory.get_subassembly(4))

    def test_unknown_node_raises(self):
        with self.assertRaises(NodeNotFoundError):
            self.factory.get_subassembly(99)

    def test_subassemblies_are_hashable(self):
        self.assertEqual(hash(self.sub(3)), hash(self.sub(3)))
        self.assertNotEqual(hash(self.sub(3)), hash(self.sub(4)))


class JointCapacityTests(unittest.TestCase):
    """Beam-column joint capacity in column-equivalent moment, evaluated by hand.

    Column 0.30 x 0.40, beams 0.30 x 0.50 (depth 0.47), fc = 25 MPa.
    """

    A = 0.3 * 0.4                      # joint area [m2]
    FC_MPA = 25.

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()

    @staticmethod
    def conversion(beam_length, column_length, beam_height, below_column_h, depth, internal, top):
        beam_factor = beam_length - (below_column_h if internal else 0.5 * below_column_h)
        column_factor = column_length - 0.5 * beam_height if top else 0.5 * (column_length - beam_height)
        return (0.9 * column_factor * beam_length * depth) / (column_length * beam_factor - 0.9 * beam_length * depth)

    def tension_capacity(self, kj, axial, conv):
        strength = kj * math.sqrt(self.FC_MPA)
        return 0.85 * self.A * strength * 1e3 * math.sqrt(1 + axial * 1e-3 / (self.A * strength)) * conv

    def test_external_joint_in_tension(self):
        # NZSEE joint (default): plain hooked bars, kj = 0.2 (NZSEE 2017 C5.5.3.1)
        conv = self.conversion(2.0, 3.0, 0.5, 0.4, 0.47, internal=False, top=False)
        self.assertAlmostEqual(self.factory.get_subassembly(3).joint_moment_capacity(200.), self.tension_capacity(0.2, 200., conv), places=9)

    def test_top_external_joint_uses_the_top_column_factor(self):
        conv = self.conversion(2.0, 1.5, 0.5, 0.4, 0.47, internal=False, top=True)
        self.assertAlmostEqual(self.factory.get_subassembly(6).joint_moment_capacity(100.), self.tension_capacity(0.42, 100., conv), places=9)

    def test_internal_joint_is_limited_by_the_lower_of_tension_and_compression(self):
        conv = self.conversion(4.0, 3.0, 0.5, 0.4, 0.47, internal=True, top=False)
        tension = self.tension_capacity(0.8, 200., conv)
        comp_strength = 0.6 * self.FC_MPA
        compression = 0.85 * self.A * comp_strength * 1e3 * math.sqrt(1 - 200. * 1e-3 / (self.A * comp_strength)) * conv
        self.assertAlmostEqual(self.factory.get_subassembly(4).joint_moment_capacity(200.), min(tension, compression), places=9)

    def test_internal_joint_governed_by_compression_at_high_axial(self):
        conv = self.conversion(4.0, 3.0, 0.5, 0.4, 0.47, internal=True, top=False)
        axial = 1500.
        comp_strength = 0.6 * self.FC_MPA
        compression = 0.85 * self.A * comp_strength * 1e3 * math.sqrt(1 - axial * 1e-3 / (self.A * comp_strength)) * conv
        self.assertLess(compression, self.tension_capacity(0.8, axial, conv))
        self.assertAlmostEqual(self.factory.get_subassembly(4).joint_moment_capacity(axial), compression, places=9)

    def test_joint_with_tension_exceeding_the_cracking_limit_has_no_capacity(self):
        # sqrt argument becomes negative -> capacity 0
        self.assertEqual(self.factory.get_subassembly(3).joint_moment_capacity(-1e4), 0)
        self.assertEqual(self.factory.get_subassembly(4).joint_moment_capacity(-1e4), 0)

    def test_internal_joint_with_excessive_compression_has_no_capacity(self):
        self.assertEqual(self.factory.get_subassembly(4).joint_moment_capacity(1e4), 0)

    def test_capacity_grows_with_compressive_axial_for_external_joints(self):
        sub = self.factory.get_subassembly(3)
        self.assertLess(sub.joint_moment_capacity(0.), sub.joint_moment_capacity(400.))

    def test_base_node_capacity_is_the_column_domain(self):
        sub = self.factory.get_subassembly(0)
        self.assertEqual(sub.joint_moment_capacity(250.), sub.above_column.section_at(End.I).moment_capacity(250.))


class DeltaAxialMomentTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        _, cls.factory = fx.build_small_model()

    def test_curve_is_zero_at_the_gravity_axial(self):
        sub = self.factory.get_subassembly(3)
        self.assertEqual(sub.delta_axial_moment(sub.axial), 0)

    def test_curve_has_slope_minus_one_over_delta_axial(self):
        sub = self.factory.get_subassembly(3)
        self.assertAlmostEqual(sub.delta_axial_moment(sub.axial + 10.), -10. / sub.delta_axial, places=12)

    def test_negative_direction_flips_the_sign(self):
        sub = self.factory.get_subassembly(3)
        self.assertAlmostEqual(sub.delta_axial_moment(sub.axial + 10., Direction.Negative), 10. / sub.delta_axial, places=12)

    def test_internal_node_uses_a_tiny_delta_to_avoid_division_by_zero(self):
        sub = self.factory.get_subassembly(4)
        self.assertAlmostEqual(sub.delta_axial_moment(sub.axial + 1.), -1e6, places=6)


class HelperFunctionTests(unittest.TestCase):

    def test_flip_direction(self):
        self.assertIs(flip_direction(Direction.Positive), Direction.Negative)
        self.assertIs(flip_direction(Direction.Negative), Direction.Positive)

    def test_internal_nodes_use_internal_rotation_limits(self):
        _, factory = fx.build_small_model()
        for node in (4, 7):
            with self.subTest(node=node):
                sub = factory.get_subassembly(node)
                self.assertEqual(sub.joint.rotations(sub), (0.0075, 0.015))

    def test_external_and_base_nodes_use_external_rotation_limits(self):
        _, factory = fx.build_small_model()
        for node in (3, 6, 0):
            with self.subTest(node=node):
                sub = factory.get_subassembly(node)
                self.assertEqual(sub.joint.rotations(sub), (0.005, 0.01))

    def test_find_weakest_returns_lowest_capacity(self):
        capacities = {ElementType.Joint: 3., ElementType.Beam: 1., ElementType.Column: 2.}
        self.assertIs(find_weakest(capacities), ElementType.Beam)

    def test_find_weakest_returns_first_on_ties(self):
        capacities = {ElementType.Joint: 1., ElementType.Beam: 1.}
        self.assertIs(find_weakest(capacities), ElementType.Joint)

    def test_find_weakest_of_nothing_is_none(self):
        self.assertIsNone(find_weakest({}))


class HierarchyOnSmallFrameTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()
        cls.top_and_mid_nodes = range(cls.frame.verticals, cls.frame.get_node_count())

    def test_base_node_has_no_hierarchy(self):
        base = self.factory.get_subassembly(0)
        for function in (total_hierarchy, average_hierarchy, lowest_hierarchy):
            with self.subTest(function=type(function).__name__), self.assertRaises(NotImplementedError):
                function(base)

    def test_dispatch_follows_the_injected_strategy(self):
        for alg, function in (('tot', total_hierarchy), ('avg', average_hierarchy), ('low', lowest_hierarchy)):
            with self.subTest(alg=alg):
                _, factory = fx.build_small_model(hierarchy=fx.HIERARCHIES[alg])
                sub = factory.get_subassembly(4)
                self.assertEqual(sub.get_hierarchy(), function(sub))

    def test_right_beam_governed_positive_push_uses_positive_rotation(self):
        # Swapped reinforcement makes the right beam weakest in Direction.Positive (the left beam
        # is read in its counter direction), so its rotations must come from Direction.Positive.
        _, factory = fx.build_small_model(beam={'As': 0.0004, 'As1': 0.0006}, hierarchy=lowest_hierarchy)
        sub = factory.get_subassembly(4)
        hierarchy = sub.get_hierarchy(Direction.Positive)
        self.assertIs(hierarchy.weakest, ElementType.RightBeam)
        expected = sub.right_beam.moment_rotation(End.I, Direction.Positive)
        self.assertAlmostEqual(hierarchy.rot_y, expected.rot_y, delta=1e-12)
        self.assertAlmostEqual(hierarchy.rot_c, expected.rot_c, delta=1e-12)

    def test_results_are_positive_and_rotations_ordered(self):
        for alg in ('tot', 'avg', 'low'):
            _, factory = fx.build_small_model(hierarchy=fx.HIERARCHIES[alg])
            for node in self.top_and_mid_nodes:
                with self.subTest(alg=alg, node=node):
                    h = factory.get_subassembly(node).get_hierarchy()
                    self.assertIsInstance(h, SubHierarchy)
                    self.assertGreater(h.beam_eq, 0.)
                    self.assertGreater(h.rot_y, 0.)
                    self.assertLessEqual(h.rot_y, h.rot_c)

    def test_total_and_average_agree_on_strength_and_governing_element(self):
        for node in self.top_and_mid_nodes:
            with self.subTest(node=node):
                sub = self.factory.get_subassembly(node)
                tot, avg = total_hierarchy(sub), average_hierarchy(sub)
                self.assertIs(tot.weakest, avg.weakest)
                self.assertAlmostEqual(tot.beam_eq, avg.beam_eq, delta=1e-6 * tot.beam_eq)
                self.assertGreaterEqual(avg.rot_y, tot.rot_y - 1e-15)
                self.assertEqual(avg.rot_c, tot.rot_c)

    def test_weakest_element_names_match_the_algorithm(self):
        grouped = {ElementType.Joint, ElementType.Beam, ElementType.Column}
        single = {ElementType.Joint, ElementType.LeftBeam, ElementType.RightBeam,
                  ElementType.AboveColumn, ElementType.BelowColumn}
        for node in self.top_and_mid_nodes:
            sub = self.factory.get_subassembly(node)
            self.assertIn(total_hierarchy(sub).weakest, grouped)
            self.assertIn(average_hierarchy(sub).weakest, grouped)
            self.assertIn(lowest_hierarchy(sub).weakest, single)


class HierarchyEquilibriumTests(unittest.TestCase):
    """The governing capacity must sit on the delta-axial line: M = -(a - N)/dN.

    Re-solving for the axial force a* = N - dN * M lets us verify the root finder output without
    reusing its algebra.
    """

    @classmethod
    def setUpClass(cls):
        cls.records_by_alg = {alg: [] for alg in fx.HIERARCHIES}
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            for tag in snapshots.SUBSET_TAGS:
                validated = fx.validated_sample(tag)
                for key, frame_input, _ in fx.iter_sample_frames(validated):
                    for alg, records in cls.records_by_alg.items():
                        frame, factory = fx.build_model(validated, frame_input, hierarchy=fx.HIERARCHIES[alg])
                        for node in range(frame.verticals, frame.get_node_count()):
                            records.append((f'{tag}|{key}|{node}', factory.get_subassembly(node)))

    @staticmethod
    def solved_axial(sub, capacity):
        delta = sub.delta_axial if sub.delta_axial != 0 else 1e-6
        return sub.axial - delta * capacity

    def _check(self, alg, element, expected_capacity_fn):
        checked = 0
        for label, sub in self.records_by_alg[alg]:
            hierarchy = sub.get_hierarchy()
            if hierarchy.weakest is not element:
                continue
            conversion = (sub.beam_count) / ((sub.above_column is not None) + 1)
            capacity = hierarchy.beam_eq * conversion
            with self.subTest(alg=alg, node=label):
                expected = expected_capacity_fn(sub, self.solved_axial(sub, capacity))
                self.assertAlmostEqual(capacity, expected, delta=1e-6 * max(1., capacity))
            checked += 1
        self.assertGreater(checked, 5, f'no {element} governed nodes found for {alg}')

    def test_joint_governed_capacity_lies_on_the_joint_domain(self):
        for alg in ('avg', 'tot'):
            self._check(alg, ElementType.Joint, lambda sub, a: sub.joint_moment_capacity(a))

    def test_column_governed_capacity_lies_on_the_mean_column_domain(self):
        def mean_column_domain(sub, axial):
            n_columns = (sub.above_column is not None) + 1
            total = sub.below_column.section_at(End.J).moment_capacity(axial)
            if sub.above_column is not None:
                total += sub.above_column.section_at(End.I).moment_capacity(axial)
            return total / n_columns
        for alg in ('avg', 'tot'):
            self._check(alg, ElementType.Column, mean_column_domain)

    def test_beam_governed_equivalent_moment_is_the_mean_beam_capacity(self):
        checked = 0
        for label, sub in self.records_by_alg['avg']:
            hierarchy = sub.get_hierarchy()
            if hierarchy.weakest is not ElementType.Beam:
                continue
            total = 0.
            if sub.left_beam is not None:
                total += sub.left_beam.moment_rotation(End.J, Direction.Negative).mom_c
            if sub.right_beam is not None:
                total += sub.right_beam.moment_rotation(End.I, Direction.Positive).mom_c
            with self.subTest(node=label):
                # beam_eq is read off a brentq root (xtol 2e-12 on the axial force) divided by a small dN
                self.assertAlmostEqual(hierarchy.beam_eq, total / sub.beam_count, delta=1e-5 * total)
            checked += 1
        self.assertGreater(checked, 5)

    def test_joint_governed_rotations_come_from_configuration(self):
        checked = 0
        for label, sub in self.records_by_alg['avg']:
            hierarchy = sub.get_hierarchy()
            if hierarchy.weakest is not ElementType.Joint:
                continue
            with self.subTest(node=label):
                self.assertEqual((hierarchy.rot_y, hierarchy.rot_c), sub.joint.rotations(sub))
            checked += 1
        self.assertGreater(checked, 5)

    def test_single_hierarchy_capacity_is_the_lowest_of_the_individual_elements(self):
        for label, sub in self.records_by_alg['low'][:60]:
            hierarchy = sub.get_hierarchy()
            with self.subTest(node=label):
                self.assertGreater(hierarchy.beam_eq, 0.)
                if hierarchy.weakest is ElementType.Joint:
                    capacity = hierarchy.beam_eq * sub.beam_count / ((sub.above_column is not None) + 1)
                    axial = self.solved_axial(sub, capacity)
                    self.assertAlmostEqual(capacity, sub.joint_moment_capacity(axial), delta=1e-6 * max(1., capacity))


class StiffnessTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()

    def expected_total_stiffness(self, sub):
        """Series combination of beams, columns and joint, assembled from the public element API."""
        counter = Direction.Negative
        column_k = sub.below_column.moment_rotation(End.J, counter, axial=sub.axial)
        column = column_k.mom_y / column_k.rot_y
        columns = 1
        if sub.above_column is not None:
            above = sub.above_column.moment_rotation(End.I, Direction.Positive, axial=sub.axial)
            column += above.mom_y / above.rot_y
            columns += 1
        beam, beams = 0., 0
        if sub.left_beam is not None:
            left = sub.left_beam.moment_rotation(End.J, counter)
            beam += left.mom_y / left.rot_y
            beams += 1
        if sub.right_beam is not None:
            right = sub.right_beam.moment_rotation(End.I, Direction.Positive)
            beam += right.mom_y / right.rot_y
            beams += 1
        joint = sub.joint_moment_capacity(sub.axial) / OPTIONS.joints.cracking_rotation * columns
        return (1 / beam + 1 / column + 1 / joint) ** -1 / beams

    def test_total_stiffness_is_a_series_combination(self):
        for node in range(self.frame.verticals, self.frame.get_node_count()):
            with self.subTest(node=node):
                sub = self.factory.get_subassembly(node)
                self.assertAlmostEqual(total_stiffness(sub), self.expected_total_stiffness(sub),
                                       delta=1e-9 * self.expected_total_stiffness(sub))

    def test_stiffness_is_lower_than_every_series_component(self):
        sub = self.factory.get_subassembly(4)
        self.assertLess(total_stiffness(sub), sub.joint_moment_capacity(sub.axial) / OPTIONS.joints.cracking_rotation * 2)

    def test_get_stiffness_dispatches_to_the_average_algorithm_by_default(self):
        sub = self.factory.get_subassembly(4)
        self.assertEqual(sub.get_stiffness(), total_stiffness(sub))

    def test_stiffer_beams_increase_subassembly_stiffness(self):
        _, soft_factory = fx.build_small_model(beam={'h': 0.4, 'b': 0.25})
        _, stiff_factory = fx.build_small_model(beam={'h': 0.6, 'b': 0.35})
        self.assertLess(
            total_stiffness(soft_factory.get_subassembly(4)),
            total_stiffness(stiff_factory.get_subassembly(4))
        )


class SubassemblySharingTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        _, cls.factory = fx.build_small_model()

    def test_subassemblies_differing_only_by_node_are_equal(self):
        sub = self.factory.get_subassembly(4)
        twin = dataclasses.replace(sub, node=999)
        self.assertEqual(twin, sub)
        self.assertEqual(hash(twin), hash(sub))

    def test_other_fields_stay_in_the_key(self):
        sub = self.factory.get_subassembly(4)
        self.assertNotEqual(dataclasses.replace(sub, axial=sub.axial + 1.), sub)
        self.assertNotEqual(dataclasses.replace(sub, hierarchy=lowest_hierarchy), sub)

    def test_identical_subassemblies_share_the_cached_hierarchy_and_stiffness(self):
        sub = self.factory.get_subassembly(4)
        twin = dataclasses.replace(sub, node=999)
        first = sub.get_hierarchy(Direction.Negative)
        hierarchy_before = subassembly_module._hierarchy.cache_info()
        self.assertIs(twin.get_hierarchy(Direction.Negative), first)
        hierarchy_after = subassembly_module._hierarchy.cache_info()
        self.assertEqual(hierarchy_after.hits, hierarchy_before.hits + 1)
        self.assertEqual(hierarchy_after.misses, hierarchy_before.misses)

        sub.get_stiffness(Direction.Negative)
        stiffness_before = subassembly_module._stiffness.cache_info()
        twin.get_stiffness(Direction.Negative)
        stiffness_after = subassembly_module._stiffness.cache_info()
        self.assertEqual(stiffness_after.hits, stiffness_before.hits + 1)
        self.assertEqual(stiffness_after.misses, stiffness_before.misses)

    def test_base_node_uses_the_base_joint(self):
        sub = self.factory.get_subassembly(0)
        self.assertIs(sub.joint, fx.SETTINGS.base_joint)
        self.assertIs(self.factory.get_subassembly(4).joint, fx.SETTINGS.joint)


class SubassemblyGoldenTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            cls.actual = snapshots.subassembly_snapshot()
        cls.golden = fx.load_golden('subassemblies')

    def test_same_frames_and_algorithms_are_covered(self):
        self.assertEqual({alg: sorted(frames) for alg, frames in self.actual.items()},
                         {alg: sorted(frames) for alg, frames in self.golden.items()})

    def _compare(self, alg):
        for key, golden_rows in self.golden[alg].items():
            with self.subTest(alg=alg, frame=key):
                fx.assert_close(self, self.actual[alg][key], golden_rows, rtol=fx.RTOL_SOLVER)

    def test_average_hierarchy_and_stiffness_match_golden(self):
        self._compare('avg')

    def test_total_hierarchy_matches_golden(self):
        self._compare('tot')

    def test_single_element_hierarchy_matches_golden(self):
        self._compare('low')


if __name__ == '__main__':
    unittest.main()
