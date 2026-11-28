import contextlib
import io
import unittest
from typing import ClassVar

from pydantic import ValidationError

from model.enums import ImportanceClass, LifeTime, SoilCategory, TopographicCategory
from model.validation.frame_input import Regular2DFrameInput
from model.validation.hazard_input import NTC2018HazardInput
from model.validation.input_validation import MultiFrameInput
from model.validation.material_validation import SimpleMaterialInput
from model.validation.section_model import (
    BasicSectionCollectionInput,
    BasicSectionInput,
)
from tests.support import fixtures as fx


def frame_kwargs(**overrides) -> dict:
    return {**fx.SMALL_FRAME, **overrides}


def build(**overrides) -> Regular2DFrameInput:
    # The validators print a notice when they correct the input
    with contextlib.redirect_stdout(io.StringIO()):
        return Regular2DFrameInput(**frame_kwargs(**overrides))


class Regular2DFrameInputTests(unittest.TestCase):

    def test_valid_input_is_accepted_unchanged(self):
        frame = build()
        self.assertEqual(frame.L, [0., 4., 8.])
        self.assertEqual(frame.H, [3., 6.])

    def test_ground_floor_height_is_dropped(self):
        frame = build(H=[0., 3., 6.])
        self.assertEqual(frame.H, [3., 6.])

    def test_ground_floor_removal_prints_notice(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            Regular2DFrameInput(**frame_kwargs(H=[0., 3., 6.]))
        self.assertIn('groung floor', buffer.getvalue())

    def test_first_length_is_prepended_when_not_zero(self):
        # later validators see the corrected L (3 verticals), so the other fields are sized for it
        frame = build(L=[4., 8.])
        self.assertEqual(frame.L, [0., 4., 8.])

    def test_unsorted_heights_are_rejected(self):
        # the exception type leaks as TypeError, tracked in test_known_defects
        with self.assertRaises((ValidationError, TypeError)):
            build(H=[6., 3.])

    def test_unsorted_lengths_are_rejected(self):
        with self.assertRaises((ValidationError, TypeError)):
            build(L=[0., 8., 4.])

    def test_masses_must_match_floor_count(self):
        with self.assertRaisesRegex(ValidationError, 'same lenght'):
            build(m=[200.])

    def test_loads_must_match_node_count(self):
        with self.assertRaisesRegex(ValidationError, 'expected: 9, got: 8'):
            build(loads=[0.] * 8)

    def test_column_tags_must_match_column_count(self):
        with self.assertRaisesRegex(ValidationError, 'column tags'):
            build(columns=[[0, 0, 0]])

    def test_beam_tags_must_match_beam_count(self):
        with self.assertRaisesRegex(ValidationError, 'beam tags'):
            build(beams=[[0, 0]])

    def test_missing_field_is_rejected(self):
        kwargs = frame_kwargs()
        del kwargs['loads']
        with self.assertRaises(ValidationError):
            Regular2DFrameInput(**kwargs)

    def test_input_is_frozen(self):
        frame = build()
        with self.assertRaises(ValidationError):
            frame.L = [0., 1.]


class BasicSectionInputTests(unittest.TestCase):
    DATA: ClassVar[dict] = {'h': 0.5, 'b': 0.3, 'As': 1e-3, 'As1': 5e-4, 'cover': 0.03, 'eq_bar_diameter': 0.016, 'Ast': 5e-5, 's': 0.2, 'name': 'B1'}

    def test_valid_section(self):
        self.assertEqual(BasicSectionInput(**self.DATA).name, 'B1')

    def test_name_is_required(self):
        data = {k: v for k, v in self.DATA.items() if k != 'name'}
        with self.assertRaises(ValidationError):
            BasicSectionInput(**data)

    def test_legacy_id_key_is_not_accepted_as_name(self):
        # Inputs/*.json use `id`; see tests/functional/test_known_defects.py
        data = {k: v for k, v in self.DATA.items() if k != 'name'}
        data['id'] = 'B1'
        with self.assertRaises(ValidationError):
            BasicSectionInput(**data)

    def test_section_is_frozen(self):
        section = BasicSectionInput(**self.DATA)
        with self.assertRaises(ValidationError):
            section.h = 1.0


class BasicSectionCollectionInputTests(unittest.TestCase):

    @staticmethod
    def section(name):
        return {**BasicSectionInputTests.DATA, 'name': name}

    def test_unique_names_are_accepted(self):
        collection = BasicSectionCollectionInput(
            columns=[self.section('C0'), self.section('C1')], beams=[self.section('B0')]
        )
        self.assertEqual([s.name for s in collection.columns], ['C0', 'C1'])

    def test_duplicate_column_names_are_rejected(self):
        with self.assertRaisesRegex(ValidationError, 'unique'):
            BasicSectionCollectionInput(columns=[self.section('C0'), self.section('C0')], beams=[])

    def test_duplicate_beam_names_are_rejected(self):
        with self.assertRaisesRegex(ValidationError, 'unique'):
            BasicSectionCollectionInput(columns=[], beams=[self.section('B0'), self.section('B0')])

    def test_same_name_in_columns_and_beams_is_allowed(self):
        BasicSectionCollectionInput(columns=[self.section('S')], beams=[self.section('S')])


class SimpleMaterialInputTests(unittest.TestCase):
    CONCRETE: ClassVar[dict] = {'name': 'C25', 'fc': 25000., 'E': 2.9e7, 'epsilon_0': 0.0007, 'epsilon_u': 0.0035}
    STEEL: ClassVar[dict] = {'name': 'B450', 'fy': 450000., 'fu': 540000., 'E': 2.1e8, 'epsilon_u': 0.075}

    def test_valid_materials(self):
        materials = SimpleMaterialInput(concrete=self.CONCRETE, steel=self.STEEL)
        self.assertEqual(materials.steel.fy, 450000.)

    def test_materials_require_name(self):
        concrete = {k: v for k, v in self.CONCRETE.items() if k != 'name'}
        with self.assertRaises(ValidationError):
            SimpleMaterialInput(concrete=concrete, steel=self.STEEL)

    def test_material_input_is_frozen(self):
        materials = SimpleMaterialInput(concrete=self.CONCRETE, steel=self.STEEL)
        with self.assertRaises(ValidationError):
            materials.concrete.fc = 1.


class NTC2018HazardInputTests(unittest.TestCase):
    DATA: ClassVar[dict] = {'ag': 0.2, 'F0': 2.5, 'Tc_star': 0.3, 'Cu': 1.5, 'Vn': 50, 'soil_category': 'B', 'topographic_category': 'T2'}

    def test_strings_are_converted_to_enums(self):
        hazard = NTC2018HazardInput(**self.DATA)
        self.assertIs(hazard.soil_category, SoilCategory.SoilB)
        self.assertIs(hazard.topographic_category, TopographicCategory.CatT2)
        self.assertIs(hazard.Cu, ImportanceClass.CuIII)
        self.assertIs(hazard.Vn, LifeTime.value2)

    def test_invalid_soil_category_is_rejected(self):
        with self.assertRaises(ValidationError):
            NTC2018HazardInput(**{**self.DATA, 'soil_category': 'Z'})

    def test_invalid_life_time_is_rejected(self):
        with self.assertRaises(ValidationError):
            NTC2018HazardInput(**{**self.DATA, 'Vn': 75})


class MultiFrameInputTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.data = fx.load_sample_input('2')
        cls.validated = MultiFrameInput(**cls.data)

    def test_sample_input_is_valid(self):
        self.assertEqual(self.validated.tag, 2)

    def test_frames_are_paired_with_counts(self):
        for frame, count in self.validated.frames.main_frames + self.validated.frames.cross_frames:
            self.assertIsInstance(frame, Regular2DFrameInput)
            self.assertIsInstance(count, int)
            self.assertGreaterEqual(count, 1)

    def test_masses_are_preserved(self):
        self.assertEqual(self.validated.masses, self.data['masses'])

    def test_input_is_frozen(self):
        with self.assertRaises(ValidationError):
            self.validated.tag = 3

    def test_every_shipped_input_validates_once_legacy_keys_are_renamed(self):
        for tag in fx.sample_tags():
            with self.subTest(tag=tag):
                self.assertEqual(MultiFrameInput(**fx.load_sample_input(tag)).tag, int(tag))


if __name__ == '__main__':
    unittest.main()
