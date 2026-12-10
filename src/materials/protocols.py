"""
Material interfaces used by sections, joints and strategies.

`ConcreteModel` and `SteelModel` list the parameters the strategies read. Units: stresses and moduli in
kPa (e.g. ``fc = 25000`` is a C25, 25 MPa), strains dimensionless. Implementations must be hashable by
value because materials are part of cache keys.

Changes from Michele's original implementation (commit 1a29efe):
- New module: the original code typed sections against the concrete `Concrete` and `Steel` classes (the
  abstract classes were commented out); consumers now depend on these Protocols.
"""
from typing import Protocol


class ConcreteModel(Protocol):
    """
    Concrete parameters read by the section strategies and joints
    """

    @property
    def name(self) -> str:
        """Identifier of the material, e.g. ``'C25'``"""
        ...

    @property
    def fc(self) -> float:
        """Compressive strength [kPa]"""
        ...

    @property
    def E(self) -> float:
        """Elastic modulus [kPa]"""
        ...

    @property
    def epsilon_u(self) -> float:
        """Ultimate compressive strain [-]"""
        ...


class SteelModel(Protocol):
    """
    Reinforcing steel parameters read by the section strategies
    """

    @property
    def name(self) -> str:
        """Identifier of the material, e.g. ``'B450C'``"""
        ...

    @property
    def fy(self) -> float:
        """Yield strength [kPa]"""
        ...

    @property
    def fu(self) -> float:
        """Ultimate (tensile) strength [kPa]"""
        ...

    @property
    def E(self) -> float:
        """Elastic modulus [kPa]"""
        ...

    @property
    def epsilon_y(self) -> float:
        """Yield strain, ``fy / E`` [-]"""
        ...

    @property
    def epsilon_u(self) -> float:
        """Ultimate strain [-], limit strain of the steel-rupture capacity point"""
        ...
