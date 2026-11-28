"""
Result values of the element strategies.

`MomentRotation`: idealised moment [kNm] and rotation [rad] at yielding and capacity of an element end,
with the `FailureType` that limits it.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from src/elements/__init__.py and made frozen; the field comments became docstrings with units.
- `FailureType` is imported from src/enums.py (was model/enums.py).
"""
from dataclasses import dataclass

from src.enums import FailureType


@dataclass(frozen=True)
class MomentRotation:
    """
    Idealised moment-rotation response of an element end

    Attributes:
        mom_y: yielding moment [kNm]
        mom_c: capacity moment [kNm]
        rot_y: yielding rotation [rad]
        rot_c: capacity rotation [rad]
        failure: mechanism that limits the capacity
    """
    mom_y: float
    mom_c: float
    rot_y: float
    rot_c: float
    failure: FailureType
