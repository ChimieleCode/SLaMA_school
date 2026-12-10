"""
Capacity curve of a frame.

`FrameCapacity` holds the name of the mechanism, the effective mass [t] and the curve as
displacements [m] and base shears [kN]. `*` scales identical frames, `+` sums two curves
on the union of their displacements, `to_dict` gives the JSON form of the results file.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `model/data_models/capacity.py` to the capacity package; `model/` no longer exists.
- Documented units, and `__add__` interpolates both curves with a single vectorised `np.interp`
  call instead of one call per displacement; same values, base shears returned as a plain list.
"""
from dataclasses import dataclass, field

import numpy as np


@dataclass
class FrameCapacity:
    """
    Capacity curve of a frame (or of a group of identical frames)

    Attributes:
        name (str): label of the mechanism
        mass (float): effective mass [t]
        disp (list[float]): displacement points of the curve [m]
        base_shear (list[float]): base shear at each displacement point [kN]
        profile_y, profile_u (list[float]): floor displacements [m] at yield and at ultimate assumed by the
            mechanism (empty when the mechanism does not provide them)
    """
    name: str
    mass: float
    disp: list[float]
    base_shear: list[float]
    profile_y: list[float] = field(default_factory=list)
    profile_u: list[float] = field(default_factory=list)

    def __mul__(self, other: float) -> 'FrameCapacity':
        """
        Scales the capacity of identical frames: mass and base shear are multiplied,
        displacements are shared.

        Args:
            other (float): number of identical frames.

        Returns:
            FrameCapacity: A new FrameCapacity instance with scaled values.
        """
        return FrameCapacity(
            name=self.name,
            mass=self.mass * other,
            disp=self.disp,
            base_shear=[bs * other for bs in self.base_shear]
        )

    def to_dict(self) -> dict:
        """
        Converts the FrameCapacity instance to a dictionary.

        Returns:
            dict: 'name', 'mass' [t] and 'curve' as a list of (displacement [m], base shear [kN]) points.
        """
        return {
            'name': self.name,
            'mass': self.mass,
            'curve': [
                (d, s) for d, s in zip(self.disp, self.base_shear)
            ]
        }

    def __add__(self, other: 'FrameCapacity') -> 'FrameCapacity':
        """
        Adds another FrameCapacity instance to this one, summing the base shears of the two
        curves on the union of their displacements. Beyond the last displacement of a curve,
        its base shear is zero.

        Args:
            other (FrameCapacity): The FrameCapacity instance to add.

        Returns:
            FrameCapacity: A new FrameCapacity instance with combined values.
        """
        # Get all the unique disps
        disps = sorted({*self.disp, *other.disp})

        self_bs = np.interp(disps, self.disp, self.base_shear, right=0.)
        other_bs = np.interp(disps, other.disp, other.base_shear, right=0.)

        return FrameCapacity(
            name=f"{self.name} + {other.name}",
            mass=self.mass + other.mass,
            disp=disps,
            base_shear=(self_bs + other_bs).tolist()
        )
