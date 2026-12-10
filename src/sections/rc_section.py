"""
Reinforced concrete section: geometry data, cached strategy evaluation and the section implementation.

Contains `RCSectionData` (geometry and reinforcement; h, b, cover in m, areas in m2, bar diameter in mm),
`RCSection` (data + materials + injected strategies) and the module-level value-keyed caches of the
strategy calls (`clear_section_caches` empties them). Axial loads are in kN, moments in kNm.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from src/sections/basic_section.py: `BasicSection` became the frozen dataclass `RCSection` and
  `BasicSectionData` became `RCSectionData` (the `from_validated_input` constructor was dropped; the
  io layer builds the data).
- The `Section` ABC is replaced by Protocols in `protocols`; `RCSection` satisfies them structurally.
- The algorithms (moment-curvature, M-N domain, shear, plastic hinge) were extracted from this file into
  strategy dataclasses in `models/`, and are injected instead of picked from a dict with the config
  read at import time removed).
- `@cache` on free functions and a cached static method is now a set of module-level caches keyed on the
  values of strategy, data, materials, direction, axial and length.
- Renamed: `domain_MN` -> `mn_domain` (returns the domain) plus `moment_capacity` (interpolation on it);
  `get_height`/`get_effective_width`/`get_depth` -> `height`/`width`/`depth` properties; `get_concrete`,
  `get_steel`, `get_section_type`, `get_section_data` -> attributes `concrete`, `steel`, `section_type`,
  `data`.
- Materials are typed with the `ConcreteModel`/`SteelModel` Protocols; docstrings state units.

The shear strategy receives the section type: the codes give different expressions for beams and
columns (NZSEE 2017 Eqs. C5.26 and C5.27, degradation of the concrete contribution).
"""
from dataclasses import dataclass
from functools import cache

import numpy as np

from src.enums import Direction, SectionType
from src.materials.protocols import ConcreteModel, SteelModel
from src.sections.protocols import (
    MNDomainStrategy,
    MomentCurvatureStrategy,
    PlasticHingeStrategy,
    ShearStrategy,
)
from src.sections.results import MNDomain, MomentCurvature, ShearEnvelope


@dataclass(frozen=True)
class RCSectionData:
    """
    Geometry and reinforcement of an RC section

    Attributes:
        h: height [m]
        b: width [m]
        As: bottom longitudinal reinforcement area [m2]
        As1: top longitudinal reinforcement area [m2]
        cover: distance from the extreme fibre to the reinforcement centroid [m]
        eq_bar_diameter: equivalent diameter of the longitudinal bars [mm]
        Ast: area of the stirrup legs [m2]
        s: stirrup spacing [m]
        name: identifier of the section
        stirrup_hook_angle: angle of the stirrup hooks [deg], None if assumed properly closed
    """
    h               : float
    b               : float
    As              : float
    As1             : float
    cover           : float
    eq_bar_diameter : float
    Ast             : float
    s               : float
    name            : str
    stirrup_hook_angle : float | None = None


# -----------------------------------------------------
# Module-level caches, keyed on hashable value objects
# -----------------------------------------------------
@cache
def _moment_curvature(model: MomentCurvatureStrategy, data: RCSectionData, concrete: ConcreteModel,
                      steel: SteelModel, direction: Direction, axial: float) -> MomentCurvature:
    """Cached call of a moment-curvature strategy, keyed on the value of every argument"""
    return model(data, concrete, steel, direction, axial)


@cache
def _mn_domain(model: MNDomainStrategy, data: RCSectionData, concrete: ConcreteModel,
               steel: SteelModel, direction: Direction) -> MNDomain:
    """Cached call of an M-N domain strategy, keyed on the value of every argument"""
    return model(data, concrete, steel, direction)


@cache
def _shear_capacity(model: ShearStrategy, data: RCSectionData, concrete: ConcreteModel,
                    steel: SteelModel, L: float, axial: float, section_type: SectionType) -> ShearEnvelope:
    """Cached call of a shear strategy, keyed on the value of every argument"""
    return model(data, concrete, steel, L, axial, section_type)


@cache
def _plastic_hinge_length(model: PlasticHingeStrategy, data: RCSectionData,
                          steel: SteelModel, L: float, concrete: ConcreteModel) -> float:
    """Cached call of a plastic hinge strategy, keyed on the value of every argument"""
    return model(data, steel, L, concrete)


def clear_section_caches() -> None:
    """
    Empties the caches of the section strategies
    """
    for helper in (_moment_curvature, _mn_domain, _shear_capacity, _plastic_hinge_length):
        helper.cache_clear()


@dataclass(frozen=True)
class RCSection:
    """
    Reinforced concrete section: data, materials and the strategies used to compute its capacities

    Attributes:
        data: geometry and reinforcement
        concrete: concrete of the section
        steel: reinforcing steel
        section_type: column or beam
        mc_model: moment-curvature strategy
        mn_model: M-N domain strategy
        shear_model: shear capacity strategy
        hinge_model: plastic hinge length strategy
        negative_moment_factor: multiplier of the negative moments (slab flange of beams), 1 if none
    """
    data: RCSectionData
    concrete: ConcreteModel
    steel: SteelModel
    section_type: SectionType
    mc_model: MomentCurvatureStrategy
    mn_model: MNDomainStrategy
    shear_model: ShearStrategy
    hinge_model: PlasticHingeStrategy
    negative_moment_factor: float = 1.0

    @property
    def height(self) -> float:
        """Overall height [m]"""
        return self.data.h

    @property
    def width(self) -> float:
        """Width [m]"""
        return self.data.b

    @property
    def depth(self) -> float:
        """Distance from the top fibre to the bottom reinforcement, height minus cover [m]"""
        return self.data.h - self.data.cover

    def moment_curvature(self, direction: Direction = Direction.Positive, axial: float = 0.) -> MomentCurvature:
        """
        Computes the yielding point and ultimate point of moment curvature

        Args:
            direction: direction of bending (positive mean lower reinforcement is in tension)
            axial: axial load [kN], rounded to 2 decimals for caching

        Returns:
            Moments [kNm] and curvatures [1/m] at yielding and capacity
        """
        mc = _moment_curvature(
            self.mc_model, self.data, self.concrete, self.steel,
            direction, round(axial, ndigits=2)
        )
        if direction is Direction.Negative and self.negative_moment_factor != 1.0:
            # flange effect of the slab on the negative moment of beams (Gentile et al. 2021: +30%;
            # NZSEE 2017 C5.5.2.1: +50% as a first approximation)
            f = self.negative_moment_factor
            mc = MomentCurvature(mom_y=f * mc.mom_y, mom_c=f * mc.mom_c, phi_y=mc.phi_y, phi_c=mc.phi_c)
        return mc

    def mn_domain(self, direction: Direction = Direction.Positive) -> MNDomain:
        """
        Computes the MN domain of the section

        Args:
            direction: direction of bending (positive mean lower reinforcement is in tension)

        Returns:
            Vertices of the domain, moments in kNm and axial loads in kN
        """
        return _mn_domain(self.mn_model, self.data, self.concrete, self.steel, direction)

    def moment_capacity(self, axial: float, direction: Direction = Direction.Positive) -> float:
        """
        Moment capacity of the section at the given axial load, interpolated on the MN domain

        Args:
            axial: axial load [kN], negative in tension
            direction: direction of bending (positive mean lower reinforcement is in tension)

        Returns:
            Moment capacity [kNm]; zero if the axial load is outside the domain
        """
        domain = self.mn_domain(direction)

        return float(
            np.interp(
                x=axial,
                xp=domain.axial,
                fp=domain.moment,
                left=0,
                right=0
            )
        )

    def shear_capacity(self, L: float, axial: float = 0.) -> ShearEnvelope:
        """
        Computes the shear capacity of the section

        Args:
            L: length of the element that contains the section [m], rounded to 2 decimals for caching
            axial: axial load [kN], rounded to 2 decimals for caching

        Returns:
            Shear capacities [kN] and the ductilities that bound their degradation
        """
        return _shear_capacity(
            self.shear_model, self.data, self.concrete, self.steel,
            round(L, ndigits=2), round(axial, ndigits=2), self.section_type
        )

    def plastic_hinge_length(self, L: float) -> float:
        """
        Computes the plastic hinge length of the section

        Args:
            L: length of the element that contains the section [m]

        Returns:
            Plastic hinge length [m]
        """
        return _plastic_hinge_length(self.hinge_model, self.data, self.steel, L, self.concrete)

    def __str__(self) -> str:
        """Multi-line description of the data and materials"""
        return f"""
        RCSection Object
        section id      : {self.data.name}
        h               : {self.data.h}
        b               : {self.data.b}
        cover           : {self.data.cover}
        As              : {self.data.As}
        As1             : {self.data.As1}
        eq_bar_diameter : {self.data.eq_bar_diameter}
        s               : {self.data.s}
        concrete        : {self.concrete.name}
        steel           : {self.steel.name}
        """
