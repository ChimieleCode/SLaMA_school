"""
Shared sample data, builders and helpers for the test suite.

Added before the refactor as a regression net (commit 23d2015); changes since: builds the model with
`RCSection`, `FrameElement` and `AnalysisSettings` strategies, loads inputs with `load_building`
(the `id` -> `name` conversion went away with the validators' alias) and knows the example analysis files.
"""
import json
from pathlib import Path

import numpy as np

from src.elements.frame_element import FrameElement, FrameElementFactory
from src.enums import SectionType
from src.frame import build_regular_frame
from src.frame.sections import FrameSections
from src.io.files import load_building
from src.io.mappers import (
    build_frame_sections,
    to_concrete,
    to_frame_geometry,
    to_steel,
)
from src.io.schemas import AnalysisOptions
from src.io.schemas.frame_input import Regular2DFrameInput
from src.io.schemas.input_validation import MultiFrameInput
from src.materials.concrete import Concrete
from src.materials.steel import Steel
from src.sections.rc_section import RCSection, RCSectionData
from src.settings import AnalysisSettings
from src.subassembly import (
    HierarchyStrategy,
    StiffnessStrategy,
    SubassemblyFactory,
    average_hierarchy,
    lowest_hierarchy,
    lowest_stiffness,
    total_hierarchy,
    total_stiffness,
)
from tests.support import compat

ROOT = compat.ROOT
INPUTS_DIR = ROOT / 'Inputs'
ANALYSES_DIR = INPUTS_DIR / 'analyses'
GOLDEN_DIR = Path(__file__).resolve().parent / 'golden'

# Tolerances: closed-form results vs results that go through the brentq root finder.
RTOL_CLOSED_FORM = 1e-9
RTOL_SOLVER = 1e-6

# the golden numbers are those of the original model: four-point M-N domain (the default is 'analytic')
OPTIONS = AnalysisOptions(sections={'mn_domain': 'four_points'})
SETTINGS = AnalysisSettings.from_options(OPTIONS)

# Option names used by the analysis file mapped to the strategies they select
HIERARCHIES: dict[str, HierarchyStrategy] = {
    'tot': total_hierarchy, 'avg': average_hierarchy, 'low': lowest_hierarchy
}
STIFFNESSES: dict[str, StiffnessStrategy] = {'avg': total_stiffness, 'low': lowest_stiffness}

CONCRETE = Concrete(name='C25', fc=25000., E=28960000., epsilon_0=0.0007, epsilon_u=0.0035)
STEEL = Steel(name='FeB38k', fy=466000., fu=650000., E=210000000., epsilon_u=0.14)

BEAM_DATA = {'h': 0.5, 'b': 0.3, 'As': 0.0006, 'As1': 0.0004, 'cover': 0.03,
                 'eq_bar_diameter': 0.016, 'Ast': 5.65e-5, 's': 0.25, 'name': 'beam'}
COLUMN_DATA = {'h': 0.4, 'b': 0.3, 'As': 0.0003, 'As1': 0.0003, 'cover': 0.03,
                   'eq_bar_diameter': 0.014, 'Ast': 5.65e-5, 's': 0.25, 'name': 'column'}


def make_section(section_type: SectionType = SectionType.Beam,
                 concrete: Concrete = CONCRETE,
                 steel: Steel = STEEL,
                 settings: AnalysisSettings = SETTINGS,
                 **overrides) -> RCSection:
    base = BEAM_DATA if section_type is SectionType.Beam else COLUMN_DATA
    return RCSection(
        data=RCSectionData(**{**base, **overrides}),
        concrete=concrete,
        steel=steel,
        section_type=section_type,
        mc_model=settings.moment_curvature,
        mn_model=settings.mn_domain,
        shear_model=settings.shear,
        hinge_model=settings.plastic_hinge
    )


def make_element(L: float = 2.0, section_type: SectionType = SectionType.Beam, **overrides) -> FrameElement:
    return FrameElement(make_section(section_type, **overrides), L, SETTINGS.moment_rotation)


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


def make_factory(frame, hierarchy: HierarchyStrategy | None = None,
                 stiffness: StiffnessStrategy | None = None) -> SubassemblyFactory:
    return SubassemblyFactory(
        frame,
        joint=SETTINGS.joint,
        base_joint=SETTINGS.base_joint,
        hierarchy=hierarchy or SETTINGS.hierarchy,
        stiffness=stiffness or SETTINGS.stiffness,
        delta_axial=SETTINGS.delta_axial
    )


def build_small_model(frame_overrides: dict | None = None, beam: dict | None = None, column: dict | None = None,
                      hierarchy: HierarchyStrategy | None = None, stiffness: StiffnessStrategy | None = None):
    """Returns (frame, subassembly_factory) for the hand-checkable frame."""
    beam_section = make_section(SectionType.Beam, **(beam or {}))
    column_section = make_section(SectionType.Column, **(column or {}))
    frame = build_regular_frame(
        geometry=to_frame_geometry(small_frame_input(**(frame_overrides or {}))),
        sections=FrameSections(columns=(column_section,), beams=(beam_section,)),
        element_factory=FrameElementFactory(SETTINGS.moment_rotation)
    )
    return frame, make_factory(frame, hierarchy, stiffness)


# -------------------------------------------------------------------------------------------------
# Sample inputs shipped in Inputs/
# -------------------------------------------------------------------------------------------------
def sample_tags() -> list[str]:
    return sorted((p.stem for p in INPUTS_DIR.glob('*.json')), key=int)


def sample_building_path(tag: str | int) -> Path:
    return INPUTS_DIR / f'{tag}.json'


def load_sample_input(tag: str | int) -> dict:
    return json.loads(sample_building_path(tag).read_text())


def validated_sample(tag: str | int) -> MultiFrameInput:
    return load_building(sample_building_path(tag))


def build_model(validated_input: MultiFrameInput, frame_input: Regular2DFrameInput,
                hierarchy: HierarchyStrategy | None = None, stiffness: StiffnessStrategy | None = None):
    """Builds (frame, subassembly_factory) the same way main_multiframe does."""
    steel = to_steel(validated_input.materials.steel)
    concrete = to_concrete(validated_input.materials.concrete)
    sections = build_frame_sections(validated_input.sections, concrete, steel, SETTINGS)
    frame = build_regular_frame(
        geometry=to_frame_geometry(frame_input), sections=sections, element_factory=FrameElementFactory(SETTINGS.moment_rotation)
    )
    return frame, make_factory(frame, hierarchy, stiffness)


def iter_sample_frames(validated_input: MultiFrameInput):
    """Yields (key, frame_input, count) for every main and cross frame of an input."""
    for kind in ('main_frames', 'cross_frames'):
        for index, (frame_input, count) in enumerate(getattr(validated_input.frames, kind)):
            yield f'{kind}:{index}', frame_input, count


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
