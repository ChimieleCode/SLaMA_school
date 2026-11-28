"""
Sidesway mechanisms of a frame and the capacity curves they produce.

Re-exports the mechanism functions and `ExhaustedCapacityError`. The legacy mechanisms
(`damaged_mixed_sidesway`, `damaged_sidesway_sub_stiff`, `mixed_sidesway_low_yielding`,
`mixed_sidesway_sub_stiff`) are re-exported for compatibility and are pending deprecation.

Changes from Michele's original implementation (commit 1a29efe):
- Also exports `ExhaustedCapacityError` and defines `__all__`; imports sorted.
- Re-exports of the legacy mechanisms are kept; the symbols themselves carry the deprecation tag.
"""
from .beam_sway import beam_sidesway
from .column_sway import column_sidesway
from .damaged_slama import damaged_mixed_sidesway, damaged_sidesway_sub_stiff
from .exceptions import ExhaustedCapacityError
from .mixed_sidesway_correctted import (
    mixed_sidesway_low_yielding,
    mixed_sidesway_sub_stiff,
)
from .mixed_sway import mixed_sidesway

__all__ = [
    'ExhaustedCapacityError',
    'beam_sidesway',
    'column_sidesway',
    'damaged_mixed_sidesway',
    'damaged_sidesway_sub_stiff',
    'mixed_sidesway',
    'mixed_sidesway_low_yielding',
    'mixed_sidesway_sub_stiff',
]
