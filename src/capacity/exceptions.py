"""
Exceptions raised by the capacity mechanisms.

`ExhaustedCapacityError` is raised by the damaged mechanisms when the damaged yielding rotation
exceeds the damaged ultimate rotation [rad] of the frame at a given peak drift.

Changes from Michele's original implementation (commit 1a29efe):
- New module: replaces the bare `AssertionError('yielding disp cannot be larger than ultimate disp')`
  of `damaged_mixed_sidesway`; the new error is a `ValueError` that carries the drift and rotations.
"""


class ExhaustedCapacityError(ValueError):
    """
    The damaged frame has no residual capacity left at the given damage level

    Damage raises the yielding rotation of the elements and lowers their ultimate rotation
    by the residual capacity reduction. When the lowest yielding rotation of the frame
    exceeds its lowest ultimate rotation no capacity curve exists: this is a physical
    outcome of a large damage drift, not a programming error.
    """

    def __init__(self, drift: float, yielding_rotation: float, ultimate_rotation: float):
        self.drift = drift
        self.yielding_rotation = yielding_rotation
        self.ultimate_rotation = ultimate_rotation
        super().__init__(
            f'no residual capacity at drift {drift:.4g}: damaged yielding rotation '
            f'{yielding_rotation:.4g} rad exceeds damaged ultimate rotation {ultimate_rotation:.4g} rad'
        )
