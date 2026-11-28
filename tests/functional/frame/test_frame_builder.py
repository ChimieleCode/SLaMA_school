"""
Tests of the frame builder: elements and lengths on uniform, mixed-beam and sample frames.

Added before the refactor as a regression net (commit 23d2015); changes since:
- Adapted to `FrameGeometry`, `FrameSections` and `FrameElementFactory`; the tests of the removed
  element collections became checks that the factory is used and that equal members compare equal.
"""
import unittest

from src.elements.frame_element import FrameElementFactory
from src.enums import SectionType
from src.frame import build_regular_frame
from src.frame.sections import FrameSections
from src.io.mappers import to_frame_geometry
from tests.support import fixtures as fx


def lengths(elements) -> list[float]:
    return sorted(e.length for e in elements)


def distinct_elements(frame) -> tuple[list, list]:
    """(columns, beams) of the frame, equal elements counted once."""
    columns, beams = {}, {}
    for node in frame.get_nodes():
        for i_node, j_node, element in frame.get_node_elements(node):
            target = columns if abs(i_node - j_node) == frame.verticals else beams
            target.setdefault(element, element)
    return list(columns), list(beams)


class BuilderOnUniformFrameTests(unittest.TestCase):
    """Uniform sections: every column is 3 - 0.5 = 2.5 m and every beam 4 - 0.5 * (0.4 + 0.4) = 3.6 m."""

    @classmethod
    def setUpClass(cls):
        cls.frame, _ = fx.build_small_model()

    def test_shear_lengths_follow_clear_dimensions(self):
        columns, beams = distinct_elements(self.frame)
        self.assertEqual(lengths(columns), [2.5])
        self.assertEqual(lengths(beams), [3.6])

    def test_identical_members_are_equal_elements(self):
        columns, beams = distinct_elements(self.frame)
        self.assertEqual(len(columns), 1)
        self.assertEqual(len(beams), 1)

    def test_every_column_has_two_arches_per_floor_boundary(self):
        # node 3 (floor 1, vertical 0): column below (0), column above (6), beam to the right (4)
        neighbours = sorted(arch[1] for arch in self.frame.get_node_elements(3))
        self.assertEqual(neighbours, [0, 4, 6])

    def test_internal_node_has_four_arches(self):
        neighbours = sorted(arch[1] for arch in self.frame.get_node_elements(4))
        self.assertEqual(neighbours, [1, 3, 5, 7])

    def test_base_node_is_connected_only_upwards(self):
        self.assertEqual(sorted(arch[1] for arch in self.frame.get_node_elements(1)), [4])

    def test_top_external_node_has_column_below_and_one_beam(self):
        self.assertEqual(sorted(arch[1] for arch in self.frame.get_node_elements(6)), [3, 7])

    def test_graph_is_undirected(self):
        for node in self.frame.get_nodes():
            for _, neighbour, element in self.frame.get_node_elements(node):
                back = [arch for arch in self.frame.get_node_elements(neighbour) if arch[1] == node]
                self.assertEqual(len(back), 1)
                self.assertIs(back[0][2], element)


class BuilderOnMixedBeamHeightsTests(unittest.TestCase):
    """Beam tags [0, 1] with heights 0.5 and 0.4 -> column clear lengths depend on the adjacent beams."""

    @classmethod
    def setUpClass(cls):
        sections = FrameSections(
            columns=(fx.make_section(SectionType.Column, name='C0'),),
            beams=(fx.make_section(SectionType.Beam, name='B0', h=0.5),
                   fx.make_section(SectionType.Beam, name='B1', h=0.4))
        )
        cls.frame = build_regular_frame(
            geometry=to_frame_geometry(fx.small_frame_input(beams=[[0, 1], [0, 1]])),
            sections=sections,
            element_factory=FrameElementFactory(fx.SETTINGS.moment_rotation)
        )

    def _column_length(self, lower_node: int) -> float:
        above = [a for a in self.frame.get_node_elements(lower_node) if a[1] == lower_node + 3]
        return above[0][2].length

    def test_first_vertical_uses_its_own_beam(self):
        self.assertEqual(self._column_length(0), 2.5)   # 3 - 0.5

    def test_internal_vertical_uses_the_taller_adjacent_beam(self):
        self.assertEqual(self._column_length(1), 2.5)   # 3 - max(0.5, 0.4)

    def test_last_vertical_uses_the_last_beam(self):
        self.assertEqual(self._column_length(2), 2.6)   # 3 - 0.4

    def test_distinct_column_lengths_create_distinct_elements(self):
        self.assertEqual(lengths(distinct_elements(self.frame)[0]), [2.5, 2.6])

    def test_beams_with_different_sections_are_distinct_elements(self):
        self.assertEqual(len(distinct_elements(self.frame)[1]), 2)


class BuilderOptionsTests(unittest.TestCase):

    def setUp(self):
        self.factory = FrameElementFactory(fx.SETTINGS.moment_rotation)
        self.column = fx.make_section(SectionType.Column, name='C')

    def test_elements_come_from_the_injected_factory(self):
        calls = []

        def recording_factory(section, L):
            calls.append((section, L))
            return self.factory(section, L)

        sections = FrameSections(columns=(self.column,), beams=(fx.make_section(SectionType.Beam),))
        build_regular_frame(to_frame_geometry(fx.small_frame_input()), sections, recording_factory)
        self.assertEqual(len(calls), 6 + 4)     # 2 floors x (3 columns + 2 beams)

    def test_lengths_are_compared_after_rounding_to_two_decimals(self):
        self.assertEqual(self.factory(self.column, 2.5), self.factory(self.column, 2.501))
        self.assertNotEqual(self.factory(self.column, 2.5), self.factory(self.column, 2.6))

    def test_sections_with_equal_data_give_equal_elements(self):
        twin = fx.make_section(SectionType.Column, name='C')
        other = fx.make_section(SectionType.Column, name='C', h=0.45)
        self.assertEqual(self.factory(self.column, 2.5), self.factory(twin, 2.5))
        self.assertNotEqual(self.factory(self.column, 2.5), self.factory(other, 2.5))

    def test_frame_has_one_node_per_load_entry(self):
        frame, _ = fx.build_small_model()
        self.assertEqual(frame.get_node_count(), len(fx.SMALL_FRAME['loads']))


class BuilderOnSampleInputsTests(unittest.TestCase):

    def test_every_sample_frame_builds_with_consistent_node_count(self):
        for tag in fx.sample_tags():
            validated = fx.validated_sample(tag)
            for key, frame_input, _ in fx.iter_sample_frames(validated):
                with self.subTest(tag=tag, frame=key):
                    frame, _ = fx.build_model(validated, frame_input)
                    self.assertEqual(frame.get_node_count(), frame.verticals * (frame.floors + 1))


if __name__ == '__main__':
    unittest.main()
