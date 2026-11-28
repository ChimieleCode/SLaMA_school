"""
Frame element implementation with value-keyed caching of its moment-rotation.

`FrameElement` is a frozen member with one section and a net length [m] (rounded to 2 decimals) that
delegates the moment-rotation to an injected strategy; `FrameElementFactory` builds elements sharing the
strategy and `clear_element_caches` empties the cache.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `BasicElement` in src/elements/basic_element.py; the moment-rotation algorithm moved to
  `models/shear_interaction.py` and is injected as a `MomentRotationStrategy`.
- `@cache` on the instance method is now a module-level cache keyed on the element value, direction,
  axial load and shear flag; the `match()` method and `ElementCollection` (de-duplication by search in a
  list, whose `@cache` returned stale elements after `reset`) are replaced by value equality of the
  frozen dataclass.
- The `Element` ABC is replaced by Protocols; `get_element_lenght`, `get_plastic_hinge_lenght` and
  `get_section` became `length`, `plastic_hinge_length(end)` and `section_at(end)`.
- `moment_rotation` now takes the member `end` and the keyword `shear_interaction` (was
  `consider_shear_iteraction`, with a different argument order).
"""
from dataclasses import dataclass
from functools import cache

from src.elements.protocols import ElementModel, End, MomentRotationStrategy
from src.elements.results import MomentRotation
from src.enums import Direction
from src.sections.protocols import SectionModel


@cache
def _moment_rotation(element: 'FrameElement', direction: Direction,
                     axial: float, shear_interaction: bool) -> MomentRotation:
    """
    Cached moment-rotation of an element, shared by every element with equal value

    Args:
        element: hashable element
        direction: direction of bending
        axial: axial load on the section [kN]
        shear_interaction: consider the limiting capability of shear capacity

    Returns:
        Moment-rotation envelope of the element
    """
    # One section per element: both ends give the same result, so the end is not part of the key
    return element.mr_model(element, End.I, direction, axial, shear_interaction)


def clear_element_caches() -> None:
    """
    Empties the moment-rotation cache
    """
    _moment_rotation.cache_clear()


@dataclass(frozen=True)
class FrameElement:
    """
    Frame member with one section and a net length (rounded to 2 decimals)

    Attributes:
        section: section of the whole member
        L: net length [m]
        mr_model: strategy computing the moment-rotation of the member ends
    """
    section: SectionModel
    L: float
    mr_model: MomentRotationStrategy

    def __post_init__(self) -> None:
        object.__setattr__(self, 'L', round(self.L, ndigits=2))

    @property
    def length(self) -> float:
        """Net length of the member [m]"""
        return self.L

    def section_at(self, end: End) -> SectionModel:
        """Section at the given end (the same along the whole member)"""
        return self.section

    def moment_rotation(self, end: End, direction: Direction = Direction.Positive,
                        axial: float = 0., shear_interaction: bool = True) -> MomentRotation:
        """
        Computes the moment rotation of the element

        Args:
            end: end of the element where the hinge forms
            direction: direction of bending (positive mean lower reinforcement is in tension)
            axial: axial load on the section [kN]
            shear_interaction: consider the limiting capability of shear capacity

        Returns:
            Moment-rotation envelope of the element end
        """
        return _moment_rotation(self, direction, axial, shear_interaction)

    def plastic_hinge_length(self, end: End) -> float:
        """Plastic hinge length of the member [m]"""
        return self.section.plastic_hinge_length(self.L)

    def __str__(self) -> str:
        """Description of the section followed by the length"""
        return self.section.__str__() + f'L               : {self.L}\n'


@dataclass(frozen=True)
class FrameElementFactory:
    """
    Builds `FrameElement` objects sharing one moment-rotation strategy

    Attributes:
        mr_model: strategy computing the moment-rotation of the member ends
    """
    mr_model: MomentRotationStrategy

    def __call__(self, section: SectionModel, L: float) -> ElementModel:
        """
        Args:
            section: section of the member
            L: net length [m]

        Returns:
            Element with the given section and length
        """
        return FrameElement(section, L, self.mr_model)
