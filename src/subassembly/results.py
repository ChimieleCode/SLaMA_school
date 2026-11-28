"""
Results of the hierarchy of strength.

`SubHierarchy`: beam-equivalent moment [kNm], yielding and ultimate rotations [rad] and the weakest element
of a subassembly.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from src/subassembly.py and made frozen (it is a cached result); fields are unchanged.
- Docstring documents fields and units.
"""

from dataclasses import dataclass

from src.enums import ElementType


@dataclass(frozen=True)
class SubHierarchy:
    """
    Outcome of the hierarchy of strength of a subassembly.

    Attributes:
        beam_eq: beam-equivalent moment of the weakest element [kNm].
        rot_y: yielding rotation of the weakest element [rad].
        rot_c: ultimate (collapse) rotation of the weakest element [rad].
        weakest: element that governs the subassembly.
    """
    beam_eq: float
    rot_y: float
    rot_c: float
    weakest: ElementType
