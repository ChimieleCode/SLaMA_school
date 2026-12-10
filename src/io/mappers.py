"""
Explicit hand-off from validated (pydantic) input to domain objects.

`to_concrete`, `to_steel`, `to_section_data`, `to_frame_geometry`, `to_hazard_parameters` and
`build_frame_sections` turn the validated input (stresses in kPa, lengths in m, masses in t) into the
materials, sections, frame geometry and hazard parameters of the analysis.

Changes from Michele's original implementation (commit 1a29efe):
- New module: replaces `Steel(**validated.__dict__)`, `BasicSectionCollectionBuilder` in
  `src/scripts/popolate_section_collection.py` and the validated frame passed straight to the
  builder; each field is now copied by name, so the domain layer does not import pydantic.
"""
from src.enums import SectionType
from src.frame.geometry import FrameGeometry
from src.frame.sections import FrameSections
from src.hazard.parameters import NTC2018HazardParameters
from src.io.schemas import (
    BasicSectionCollectionInput,
    BasicSectionInput,
    NTC2018HazardInput,
    Regular2DFrameInput,
    SimpleConcreteInput,
    SimpleSteelInput,
)
from src.materials.concrete import Concrete
from src.materials.steel import Steel
from src.sections.rc_section import RCSection, RCSectionData
from src.settings import AnalysisSettings


def to_concrete(validated: SimpleConcreteInput) -> Concrete:
    """
    Builds the concrete material from its validated input

    Args:
        validated (SimpleConcreteInput): `materials.concrete` of the input file (stresses in kPa)

    Returns:
        Concrete: concrete material
    """
    return Concrete(
        name=validated.name,
        fc=validated.fc,
        E=validated.E,
        epsilon_0=validated.epsilon_0,
        epsilon_u=validated.epsilon_u
    )


def to_steel(validated: SimpleSteelInput) -> Steel:
    """
    Builds the reinforcement steel from its validated input

    Args:
        validated (SimpleSteelInput): `materials.steel` of the input file (stresses in kPa)

    Returns:
        Steel: steel material
    """
    return Steel(
        name=validated.name,
        fy=validated.fy,
        fu=validated.fu,
        E=validated.E,
        epsilon_u=validated.epsilon_u
    )


def to_section_data(validated: BasicSectionInput) -> RCSectionData:
    """
    Builds the geometric and reinforcement data of a section from its validated input

    Args:
        validated (BasicSectionInput): one entry of `sections.columns` or `sections.beams` (lengths in m, areas in m²)

    Returns:
        RCSectionData: section data
    """
    return RCSectionData(
        h=validated.h,
        b=validated.b,
        As=validated.As,
        As1=validated.As1,
        cover=validated.cover,
        eq_bar_diameter=validated.eq_bar_diameter,
        Ast=validated.Ast,
        s=validated.s,
        name=validated.name,
        stirrup_hook_angle=validated.stirrup_hook_angle
    )


def to_frame_geometry(validated: Regular2DFrameInput) -> FrameGeometry:
    """
    Builds the frame geometry from a validated frame description

    Args:
        validated (Regular2DFrameInput): one frame of `frames.main_frames` or `frames.cross_frames`

    Returns:
        FrameGeometry: immutable frame description (lengths in m, masses in t, loads in kN)
    """
    return FrameGeometry(
        L=tuple(validated.L),
        H=tuple(validated.H),
        m=tuple(validated.m),
        loads=tuple(validated.loads),
        columns=tuple(tuple(floor) for floor in validated.columns),
        beams=tuple(tuple(floor) for floor in validated.beams)
    )


def to_hazard_parameters(validated: NTC2018HazardInput) -> NTC2018HazardParameters:
    """
    Builds the NTC2018 site parameters from their validated input

    Args:
        validated (NTC2018HazardInput): site parameters (ag in g, Tc* in s)

    Returns:
        NTC2018HazardParameters: immutable site parameters
    """
    return NTC2018HazardParameters(
        ag=validated.ag,
        F0=validated.F0,
        Tc_star=validated.Tc_star,
        Cu=validated.Cu,
        Vn=validated.Vn,
        soil_category=validated.soil_category,
        topographic_category=validated.topographic_category
    )


def to_materials(validated) -> tuple[dict, dict]:
    """
    Concretes and steels of the `materials` key by name (lists are allowed)

    Returns:
        (concretes, steels): dicts name -> material, in input order (the first is the default)
    """
    def as_list(x):
        return x if isinstance(x, list) else [x]
    return ({c.name: to_concrete(c) for c in as_list(validated.concrete)},
            {s.name: to_steel(s) for s in as_list(validated.steel)})


def build_frame_sections(
        validated: BasicSectionCollectionInput,
        concrete: Concrete | dict,
        steel: Steel | dict,
        settings: AnalysisSettings) -> FrameSections:
    """
    Builds the column and beam sections of the frames with the analysis strategies

    Args:
        validated (BasicSectionCollectionInput): `sections` of the input file
        concrete (Concrete): concrete of every section
        steel (Steel): reinforcement steel of every section
        settings (AnalysisSettings): strategies for moment-curvature, MN domain, shear and plastic hinge

    Returns:
        FrameSections: sections in the order of the input file, indexed by the element tags of the frames
    """
    concretes = concrete if isinstance(concrete, dict) else {concrete.name: concrete}
    steels = steel if isinstance(steel, dict) else {steel.name: steel}

    def pick(materials: dict, name: str | None, kind: str):
        if name is None:
            return next(iter(materials.values()))
        if name not in materials:
            raise ValueError(f'{kind} {name!r} of a section is not among the materials {list(materials)}')
        return materials[name]

    def make_section(section: BasicSectionInput, section_type: SectionType) -> RCSection:
        """Builds one reinforced concrete section of the given type"""
        is_column = section_type is SectionType.Column
        return RCSection(
            data=to_section_data(section),
            concrete=pick(concretes, section.concrete_id, 'concrete'),
            steel=pick(steels, section.steel_id, 'steel'),
            section_type=section_type,
            mc_model=(settings.column_moment_curvature or settings.moment_curvature) if is_column
            else settings.moment_curvature,
            mn_model=(settings.column_mn_domain or settings.mn_domain) if is_column else settings.mn_domain,
            shear_model=settings.shear,
            hinge_model=settings.plastic_hinge,
            negative_moment_factor=1.0 if is_column else settings.beam_negative_moment_factor
        )

    return FrameSections(
        columns=tuple(make_section(section, SectionType.Column) for section in validated.columns),
        beams=tuple(make_section(section, SectionType.Beam) for section in validated.beams)
    )
