"""
Element interfaces: the member seen by subassemblies and the strategy computing its moment-rotation.

Contains `End` (I/J), `ElementModel`, `MomentRotationStrategy` and `ElementFactory`.

Changes from Michele's original implementation (commit 1a29efe):
- New module: replaces the `Element` ABC of src/elements/__init__.py with Protocols.
- `End` is new: consumers state which end of a member they read (sections are per end), instead of the
  element exposing a single section through `get_section()`.
- `MomentRotationStrategy` and `ElementFactory` are new injection points (the element class was passed as
  a type to `ElementCollection`).
"""
from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.elements.results import MomentRotation
    from src.enums import Direction
    from src.sections.protocols import SectionModel


class End(Enum):
    """
    End of a member
    """
    I = 'i'     # start node: left for beams, bottom for columns
    J = 'j'     # end node: right for beams, top for columns


class ElementModel(Protocol):
    """
    Frame member: a net length and the sections at its ends
    """

    @property
    def length(self) -> float:
        """Net length of the member [m]"""
        ...

    def section_at(self, end: End) -> SectionModel:
        """Section at the given end of the member"""
        ...

    def moment_rotation(self, end: End, direction: Direction, axial: float = 0.,
                        shear_interaction: bool = True) -> MomentRotation:
        """Moment-rotation response of the hinge at the given end"""
        ...

    def plastic_hinge_length(self, end: End) -> float:
        """Plastic hinge length at the given end [m]"""
        ...


class MomentRotationStrategy(Protocol):
    """
    Computes the moment-rotation response of an element end
    """

    def __call__(self, element: ElementModel, end: End, direction: Direction,
                 axial: float, shear_interaction: bool) -> MomentRotation:
        """Moment-rotation of ``element`` at ``end`` for the bending ``direction`` and ``axial`` load [kN]"""
        ...


class ElementFactory(Protocol):
    """
    Builds an element from a section and a net length
    """

    def __call__(self, section: SectionModel, L: float) -> ElementModel:
        """Element with ``section`` and net length ``L`` [m]"""
        ...
