"""
Concrete material implementation.

`Concrete` is a frozen dataclass with name, strength `fc`, modulus `E` [kPa] and strains `epsilon_0`,
`epsilon_u` [-]; it satisfies `ConcreteModel` and is hashable, so it can be part of cache keys.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from src/concrete/concrete.py; fields are unchanged.
- Removed the commented-out abstract class; `ConcreteModel` in `protocols` is the interface.
- Docstring documents fields and units (kPa).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Concrete:
    """
    Concrete described by its strength and strain limits (satisfies `ConcreteModel`)

    The section strategies use it through an elastic branch (``E``) up to yielding and a
    rectangular stress block (``fc``) at ultimate strain (``epsilon_u``).

    Attributes:
        name: identifier of the material
        fc: compressive strength [kPa]
        E: elastic modulus [kPa]
        epsilon_0: strain at peak stress [-] (stored, not used by any current strategy)
        epsilon_u: ultimate compressive strain [-]
    """
    name        : str
    fc          : float
    E           : float
    epsilon_0   : float
    epsilon_u   : float
