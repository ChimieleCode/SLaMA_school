"""
Reinforcing steel material implementation.

`Steel` is a frozen dataclass with name, strengths `fy`, `fu`, modulus `E` [kPa] and ultimate strain
`epsilon_u` [-]; the yield strain `epsilon_y = fy / E` is a derived property. It satisfies `SteelModel`.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from src/steel/steel.py; fields are unchanged.
- `epsilon_y` is a plain property: `@property` stacked on `@cache` was dropped (the value is one division).
- Removed the commented-out abstract class; `SteelModel` in `protocols` is the interface.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Steel:
    """
    Reinforcing steel described by yield/ultimate strengths (satisfies `SteelModel`)

    The section strategies use it as elastic up to ``fy`` and perfectly plastic after;
    ``fu`` only enters the plastic hinge length.

    Attributes:
        name: identifier of the material
        fy: yield strength [kPa]
        fu: ultimate strength [kPa]
        E: elastic modulus [kPa]
        epsilon_u: ultimate strain [-] (limit strain of the steel-rupture capacity point)
    """
    name        : str
    fy          : float
    fu          : float
    E           : float
    epsilon_u   : float

    @property
    def epsilon_y(self) -> float:
        """Yield strain, ``fy / E`` [-]"""
        return self.fy / self.E
