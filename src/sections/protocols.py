"""
Section interfaces: strategies computing section responses and the views of a section used by elements/joints.

Strategy Protocols (`MomentCurvatureStrategy`, `MNDomainStrategy`, `ShearStrategy`, `PlasticHingeStrategy`)
and narrow section views (`SectionGeometry`, `JointSection`, `SectionResponse`, `SectionModel`).

Changes from Michele's original implementation (commit 1a29efe):
- New module: replaces the `Section` ABC of src/sections/__init__.py, which every consumer had to depend on
  in full, with Protocols split by what each consumer needs (interface segregation).
- The algorithms that `BasicSection` selected from a config-driven dict are now strategy Protocols.
- Getter methods (`get_height`, ...) became properties; `domain_MN` is `moment_capacity`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.enums import Direction, SectionType
    from src.materials.protocols import ConcreteModel, SteelModel
    from src.sections.rc_section import RCSectionData
    from src.sections.results import MNDomain, MomentCurvature, ShearEnvelope


class MomentCurvatureStrategy(Protocol):
    """
    Computes the yielding and capacity points of the moment-curvature of a section
    """

    def __call__(self, data: RCSectionData, c: ConcreteModel, s: SteelModel,
                 direction: Direction, axial: float) -> MomentCurvature:
        """Moment-curvature for the bending ``direction`` and ``axial`` load [kN]"""
        ...


class MNDomainStrategy(Protocol):
    """
    Computes the moment-axial load interaction domain of a section
    """

    def __call__(self, data: RCSectionData, c: ConcreteModel, s: SteelModel,
                 direction: Direction) -> MNDomain:
        """M-N domain for the bending ``direction``"""
        ...


class ShearStrategy(Protocol):
    """
    Computes the shear capacity envelope of a section
    """

    def __call__(self, data: RCSectionData, c: ConcreteModel, s: SteelModel,
                 L: float, axial: float, section_type: SectionType) -> ShearEnvelope:
        """Shear envelope for an element of length ``L`` [m] under ``axial`` load [kN]; beams and
        columns use different expressions in the codes (e.g. NZSEE 2017 Eqs. C5.26 and C5.27)"""
        ...


class PlasticHingeStrategy(Protocol):
    """
    Computes the plastic hinge length of a section
    """

    def __call__(self, data: RCSectionData, s: SteelModel, L: float, c: ConcreteModel) -> float:
        """Plastic hinge length [m] for an element of length ``L`` [m]; some codes use the concrete
        strength (NTC 2018 Circolare Eq. C8.7.2.6)"""
        ...


class SectionGeometry(Protocol):
    """
    Dimensions of a section
    """

    @property
    def height(self) -> float:
        """Overall height [m]"""
        ...

    @property
    def width(self) -> float:
        """Width [m]"""
        ...

    @property
    def depth(self) -> float:
        """Distance from the top fibre to the bottom reinforcement [m]"""
        ...


class JointSection(SectionGeometry, Protocol):
    """
    Section view needed by joints: dimensions and concrete
    """

    @property
    def concrete(self) -> ConcreteModel:
        """Concrete of the section"""
        ...


class SectionResponse(Protocol):
    """
    Capacities computed by a section
    """

    def moment_curvature(self, direction: Direction = ..., axial: float = ...) -> MomentCurvature:
        """Yielding and capacity points of the moment-curvature, ``axial`` in kN"""
        ...

    def moment_capacity(self, axial: float, direction: Direction = ...) -> float:
        """Moment capacity [kNm] at the ``axial`` load [kN] from the M-N domain"""
        ...

    def shear_capacity(self, L: float, axial: float = ...) -> ShearEnvelope:
        """Shear envelope for an element of length ``L`` [m] under ``axial`` load [kN]"""
        ...

    def plastic_hinge_length(self, L: float) -> float:
        """Plastic hinge length [m] for an element of length ``L`` [m]"""
        ...


class SectionModel(JointSection, SectionResponse, Protocol):
    """Composite: geometry, material and response of a section"""
