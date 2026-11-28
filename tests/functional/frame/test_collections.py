import unittest

from model.enums import SectionType
from src.collections import ElementCollection, SectionCollection
from src.elements.basic_element import BasicElement
from tests.support import fixtures as fx


class SectionCollectionTests(unittest.TestCase):

    def setUp(self):
        self.collection = SectionCollection()
        self.beam = fx.make_section(SectionType.Beam, name='B')
        self.column = fx.make_section(SectionType.Column, name='C')

    def test_starts_empty(self):
        self.assertEqual(self.collection.get_beams(), [])
        self.assertEqual(self.collection.get_columns(), [])

    def test_beams_and_columns_are_stored_separately_in_insertion_order(self):
        other_beam = fx.make_section(SectionType.Beam, name='B2')
        self.collection.add_beam(self.beam)
        self.collection.add_beam(other_beam)
        self.collection.add_column(self.column)
        self.assertEqual(self.collection.get_beams(), [self.beam, other_beam])
        self.assertEqual(self.collection.get_columns(), [self.column])

    def test_reset_clears_both_by_default(self):
        self.collection.add_beam(self.beam)
        self.collection.add_column(self.column)
        self.collection.reset()
        self.assertEqual((self.collection.get_beams(), self.collection.get_columns()), ([], []))

    def test_reset_can_be_selective(self):
        self.collection.add_beam(self.beam)
        self.collection.add_column(self.column)
        self.collection.reset(beams=False)
        self.assertEqual(self.collection.get_beams(), [self.beam])
        self.assertEqual(self.collection.get_columns(), [])
        self.collection.reset(columns=False)
        self.assertEqual(self.collection.get_beams(), [])

    def test_string_representation_lists_every_section(self):
        self.collection.add_beam(self.beam)
        self.collection.add_column(self.column)
        text = str(self.collection)
        self.assertIn('section id      : B', text)
        self.assertIn('section id      : C', text)


class ElementCollectionTests(unittest.TestCase):

    def setUp(self):
        self.collection = ElementCollection()
        self.section = fx.make_section(SectionType.Column, name='C')

    def test_adding_creates_an_element_of_the_requested_class(self):
        element = self.collection.add_column(self.section, 2.5, BasicElement)
        self.assertIsInstance(element, BasicElement)
        self.assertEqual(element.get_element_lenght(), 2.5)
        self.assertEqual(self.collection.get_columns(), [element])

    def test_same_section_and_length_returns_the_existing_element(self):
        first = self.collection.add_column(self.section, 2.5, BasicElement)
        second = self.collection.add_column(self.section, 2.5, BasicElement)
        self.assertIs(first, second)
        self.assertEqual(len(self.collection.get_columns()), 1)

    def test_lengths_are_compared_after_rounding_to_two_decimals(self):
        first = self.collection.add_column(self.section, 2.5, BasicElement)
        second = self.collection.add_column(self.section, 2.501, BasicElement)
        self.assertIs(first, second)

    def test_different_length_creates_a_new_element(self):
        first = self.collection.add_column(self.section, 2.5, BasicElement)
        second = self.collection.add_column(self.section, 2.6, BasicElement)
        self.assertIsNot(first, second)
        self.assertEqual(len(self.collection.get_columns()), 2)

    def test_sections_with_equal_data_share_an_element(self):
        twin = fx.make_section(SectionType.Column, name='C')
        first = self.collection.add_column(self.section, 2.5, BasicElement)
        second = self.collection.add_column(twin, 2.5, BasicElement)
        self.assertIs(first, second)

    def test_sections_with_different_data_do_not_share_an_element(self):
        other = fx.make_section(SectionType.Column, name='C', h=0.45)
        first = self.collection.add_column(self.section, 2.5, BasicElement)
        second = self.collection.add_column(other, 2.5, BasicElement)
        self.assertIsNot(first, second)

    def test_beams_and_columns_are_independent_lists(self):
        beam = fx.make_section(SectionType.Beam, name='B')
        self.collection.add_column(self.section, 2.5, BasicElement)
        self.collection.add_beam(beam, 3.6, BasicElement)
        self.assertEqual(len(self.collection.get_columns()), 1)
        self.assertEqual(len(self.collection.get_beams()), 1)

    def test_beam_deduplication(self):
        beam = fx.make_section(SectionType.Beam, name='B')
        self.assertIs(
            self.collection.add_beam(beam, 3.6, BasicElement),
            self.collection.add_beam(beam, 3.6, BasicElement)
        )

    def test_reset_is_selective(self):
        beam = fx.make_section(SectionType.Beam, name='B')
        self.collection.add_column(self.section, 2.5, BasicElement)
        self.collection.add_beam(beam, 3.6, BasicElement)
        self.collection.reset(beams=False)
        self.assertEqual(len(self.collection.get_beams()), 1)
        self.assertEqual(self.collection.get_columns(), [])
        self.collection.reset(columns=False)
        self.assertEqual(self.collection.get_beams(), [])

    def test_string_representation_includes_lengths(self):
        self.collection.add_column(self.section, 2.5, BasicElement)
        self.assertIn('L               : 2.5', str(self.collection))


if __name__ == '__main__':
    unittest.main()
