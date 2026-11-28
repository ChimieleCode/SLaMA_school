"""Shared sample data, builders and helpers for the test suite."""
import contextlib
import json
from pathlib import Path

import numpy as np

import src.subassembly as subassembly_module
from model.enums import SectionType
from model.validation.frame_input import Regular2DFrameInput
from model.validation.input_validation import MultiFrameInput
from src.concrete import Concrete
from src.elements.basic_element import BasicElement
from src.frame import RegularFrameBuilder
from src.scripts.popolate_section_collection import BasicSectionCollectionBuilder
from src.sections.basic_section import BasicSection, BasicSectionData
from src.steel import Steel
from tests.support import compat

ROOT = compat.ROOT
INPUTS_DIR = ROOT / 'Inputs'
GOLDEN_DIR = Path(__file__).resolve().parent / 'golden'

# Tolerances: closed-form results vs results that go through the brentq root finder.
RTOL_CLOSED_FORM = 1e-9
RTOL_SOLVER = 1e-6

CONCRETE = Concrete(name='C25', fc=25000., E=28960000., epsilon_0=0.0007, epsilon_u=0.0035)
STEEL = Steel(name='FeB38k', fy=466000., fu=650000., E=210000000., epsilon_u=0.14)

BEAM_DATA = {'h': 0.5, 'b': 0.3, 'As': 0.0006, 'As1': 0.0004, 'cover': 0.03,
                 'eq_bar_diameter': 0.016, 'Ast': 5.65e-5, 's': 0.25, 'name': 'beam'}
COLUMN_DATA = {'h': 0.4, 'b': 0.3, 'As': 0.0003, 'As1': 0.0003, 'cover': 0.03,
                   'eq_bar_diameter': 0.014, 'Ast': 5.65e-5, 's': 0.25, 'name': 'column'}


def make_section(section_type: SectionType = SectionType.Beam,
                 concrete: Concrete = CONCRETE,
                 steel: Steel = STEEL,
                 **overrides) -> BasicSection:
    base = BEAM_DATA if section_type is SectionType.Beam else COLUMN_DATA
    return BasicSection(
        section_data=BasicSectionData(**{**base, **overrides}),
        concrete=concrete,
        steel=steel,
        section_type=section_type
    )


def make_element(L: float = 2.0, section_type: SectionType = SectionType.Beam, **overrides) -> BasicElement:
    return BasicElement(make_section(section_type, **overrides), L)


# -------------------------------------------------------------------------------------------------
# Hand-checkable frame: 2 floors, 2 spans (3 verticals), uniform sections
# -------------------------------------------------------------------------------------------------
SMALL_FRAME = {
    'L': [0., 4., 8.],
    'H': [3., 6.],
    'm': [200., 100.],
    'loads': [0., 0., 0., 100., 200., 100., 100., 200., 100.],
    'columns': [[0, 0, 0], [0, 0, 0]],
    'beams': [[0, 0], [0, 0]]
}


def small_frame_input(**overrides) -> Regular2DFrameInput:
    return Regular2DFrameInput(**{**SMALL_FRAME, **overrides})


def build_small_model(frame_overrides: dict | None = None, beam: dict | None = None, column: dict | None = None):
    """Returns (frame, subassembly_factory, builder) for the hand-checkable frame."""
    beam_section = make_section(SectionType.Beam, **(beam or {}))
    column_section = make_section(SectionType.Column, **(column or {}))
    from src.collections import SectionCollection
    sections = SectionCollection()
    sections.add_beam(beam_section)
    sections.add_column(column_section)
    builder = RegularFrameBuilder(
        frame_data=small_frame_input(**(frame_overrides or {})),
        sections=sections,
        element_object=BasicElement
    )
    builder.build_frame()
    frame = builder.get_frame()
    return frame, subassembly_module.SubassemblyFactory(frame), builder


# -------------------------------------------------------------------------------------------------
# Sample inputs shipped in Inputs/
# -------------------------------------------------------------------------------------------------
def sample_tags() -> list[str]:
    return sorted((p.stem for p in INPUTS_DIR.glob('*.json')), key=int)


def load_sample_input(tag: str | int) -> dict:
    """Loads Inputs/<tag>.json, renaming legacy `id` keys to `name` (see compat.APPLIED)."""
    data = json.loads((INPUTS_DIR / f'{tag}.json').read_text())
    for group in ('columns', 'beams'):
        for section in data['sections'][group]:
            if 'id' in section and 'name' not in section:
                section['name'] = section.pop('id')
                compat.APPLIED.add('inputs_use_id_instead_of_name')
    for material in ('concrete', 'steel'):
        entry = data['materials'][material]
        if 'id' in entry and 'name' not in entry:
            entry['name'] = entry.pop('id')
            compat.APPLIED.add('inputs_use_id_instead_of_name')
    return data


def validated_sample(tag: str | int) -> MultiFrameInput:
    return MultiFrameInput(**load_sample_input(tag))


def build_model(validated_input: MultiFrameInput, frame_input: Regular2DFrameInput):
    """Builds (frame, subassembly_factory, builder) the same way main_multiframe does."""
    steel = Steel(**validated_input.materials.steel.__dict__)
    concrete = Concrete(**validated_input.materials.concrete.__dict__)
    sections = BasicSectionCollectionBuilder(
        concrete=concrete, steel=steel, section_cls=BasicSection
    ).build(validated_input.sections)
    builder = RegularFrameBuilder(
        frame_data=frame_input, sections=sections, element_object=BasicElement
    )
    builder.build_frame()
    frame = builder.get_frame()
    return frame, subassembly_module.SubassemblyFactory(frame), builder


def iter_sample_frames(validated_input: MultiFrameInput):
    """Yields (key, frame_input, count) for every main and cross frame of an input."""
    for kind in ('main_frames', 'cross_frames'):
        for index, (frame_input, count) in enumerate(getattr(validated_input.frames, kind)):
            yield f'{kind}:{index}', frame_input, count


# -------------------------------------------------------------------------------------------------
# Config override (subassembly.cfg is a module-level object read at call time)
# -------------------------------------------------------------------------------------------------
@contextlib.contextmanager
def override_subassembly_cfg(sub_hierarchy: str | None = None, sub_stiffness: str | None = None):
    from model import config
    settings = subassembly_module.cfg.subassembly_settings
    previous = (settings.sub_hierarchy, settings.sub_stiffness)
    if sub_hierarchy is not None:
        settings.sub_hierarchy = config.SubHyerarchyAlg(sub_hierarchy)
    if sub_stiffness is not None:
        settings.sub_stiffness = config.SubStiffnessAlg(sub_stiffness)
    try:
        yield
    finally:
        settings.sub_hierarchy, settings.sub_stiffness = previous


# -------------------------------------------------------------------------------------------------
# Golden data
# -------------------------------------------------------------------------------------------------
def load_golden(name: str) -> dict:
    path = GOLDEN_DIR / f'{name}.json'
    if not path.exists():
        raise FileNotFoundError(
            f'{path} is missing; create it with: .venv/bin/python -m tests.support.generate_golden'
        )
    return json.loads(path.read_text())


def assert_close(test_case, actual, expected, rtol: float = RTOL_CLOSED_FORM, atol: float = 0., path: str = ''):
    """Recursively compares nested dict/list/float/str structures."""
    if isinstance(expected, dict):
        test_case.assertIsInstance(actual, dict, path)
        test_case.assertEqual(sorted(actual), sorted(expected), f'keys differ at {path}')
        for key in expected:
            assert_close(test_case, actual[key], expected[key], rtol, atol, f'{path}/{key}')
    elif isinstance(expected, (list, tuple)):
        test_case.assertEqual(len(actual), len(expected), f'length differs at {path}')
        for index, (a, e) in enumerate(zip(actual, expected)):
            assert_close(test_case, a, e, rtol, atol, f'{path}[{index}]')
    elif isinstance(expected, bool) or expected is None or isinstance(expected, str):
        test_case.assertEqual(actual, expected, path)
    else:
        np.testing.assert_allclose(actual, expected, rtol=rtol, atol=atol, err_msg=path)
