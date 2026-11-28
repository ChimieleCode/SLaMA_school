import unittest

from model.enums import SectionType
from src.collections import ElementCollection, SectionCollection
from src.elements.basic_element import BasicElement
from src.frame import RegularFrameBuilder
from tests.support import fixtures as fx


def lengths(elements) -> list[float]:
    return sorted(e.get_element_lenght() for e in elements)


class BuilderOnUniformFrameTests(unittest.TestCase):
    """Uniform sections: every column is 3 - 0.5 = 2.5 m and every beam 4 - 0.5 * (0.4 + 0.4) = 3.6 m."""

    @classmethod
    def setUpClass(cls):
        cls.frame, _, cls.builder = fx.build_small_model()

    def test_shear_lengths_follow_clear_dimensions(self):
        elements = self.builder.get_elements()
        self.assertEqual(lengths(elements.get_columns()), [2.5])
        self.assertEqual(lengths(elements.get_beams()), [3.6])

    def test_identical_members_share_one_element_instance(self):
        elements = self.builder.get_elements()
        self.assertEqual(len(elements.get_columns()), 1)
        self.assertEqual(len(elements.get_beams()), 1)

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

    def test_get_frame_returns_the_same_object(self):
        self.assertIs(self.builder.get_frame(), self.frame)


class BuilderOnMixedBeamHeightsTests(unittest.TestCase):
    """Beam tags [0, 1] with heights 0.5 and 0.4 -> column clear lengths depend on the adjacent beams."""

    @classmethod
    def setUpClass(cls):
        sections = SectionCollection()
        sections.add_beam(fx.make_section(SectionType.Beam, name='B0', h=0.5))
        sections.add_beam(fx.make_section(SectionType.Beam, name='B1', h=0.4))
        sections.add_column(fx.make_section(SectionType.Column, name='C0'))
        cls.builder = RegularFrameBuilder(
            frame_data=fx.small_frame_input(beams=[[0, 1], [0, 1]]),
            sections=sections,
            element_object=BasicElement
        )
        cls.builder.build_frame()
        cls.frame = cls.builder.get_frame()

    def _column_length(self, lower_node: int) -> float:
        above = [a for a in self.frame.get_node_elements(lower_node) if a[1] == lower_node + 3]
        return above[0][2].get_element_lenght()

    def test_first_vertical_uses_its_own_beam(self):
        self.assertEqual(self._column_length(0), 2.5)   # 3 - 0.5

    def test_internal_vertical_uses_the_taller_adjacent_beam(self):
        self.assertEqual(self._column_length(1), 2.5)   # 3 - max(0.5, 0.4)

    def test_last_vertical_uses_the_last_beam(self):
        self.assertEqual(self._column_length(2), 2.6)   # 3 - 0.4

    def test_distinct_column_lengths_create_distinct_elements(self):
        self.assertEqual(lengths(self.builder.get_elements().get_columns()), [2.5, 2.6])

    def test_beams_with_different_sections_are_distinct_elements(self):
        self.assertEqual(len(self.builder.get_elements().get_beams()), 2)


class BuilderOptionsTests(unittest.TestCase):

    def test_injected_element_collection_is_used(self):
        collection = ElementCollection()
        sections = SectionCollection()
        sections.add_beam(fx.make_section(SectionType.Beam))
        sections.add_column(fx.make_section(SectionType.Column))
        builder = RegularFrameBuilder(fx.small_frame_input(), sections, BasicElement, element_collection=collection)
        builder.build_frame()
        self.assertIs(builder.get_elements(), collection)
        self.assertEqual(len(collection.get_columns()), 1)

    def test_default_collection_is_created_per_builder(self):
        sections = SectionCollection()
        sections.add_beam(fx.make_section(SectionType.Beam))
        sections.add_column(fx.make_section(SectionType.Column))
        first = RegularFrameBuilder(fx.small_frame_input(), sections, BasicElement)
        second = RegularFrameBuilder(fx.small_frame_input(), sections, BasicElement)
        self.assertIsNot(first.get_elements(), second.get_elements())

    def test_frame_has_one_node_per_load_entry(self):
        frame, _, _ = fx.build_small_model()
        self.assertEqual(frame.get_node_count(), len(fx.SMALL_FRAME['loads']))


class BuilderOnSampleInputsTests(unittest.TestCase):

    def test_every_sample_frame_builds_with_consistent_node_count(self):
        for tag in fx.sample_tags():
            validated = fx.validated_sample(tag)
            for key, frame_input, _ in fx.iter_sample_frames(validated):
                with self.subTest(tag=tag, frame=key):
                    frame, _, _ = fx.build_model(validated, frame_input)
                    self.assertEqual(frame.get_node_count(), frame.verticals * (frame.floors + 1))


if __name__ == '__main__':
    unittest.main()
