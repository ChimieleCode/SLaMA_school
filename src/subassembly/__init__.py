"""
Beam-column subassemblies package: the `Subassembly`, its factory and the hierarchy/stiffness strategy functions.

Changes from Michele's original implementation (commit 1a29efe):
- New package: replaces the single module src/subassembly.py (re-exports its public names).
- `Subassembly`, factory, hierarchy and stiffness strategies, results and Protocols are one module each.
"""

from src.subassembly.common import find_weakest, flip_direction
from src.subassembly.factory import SubassemblyFactory
from src.subassembly.hierarchy import (
    average_hierarchy,
    lowest_hierarchy,
    total_hierarchy,
)
from src.subassembly.protocols import (
    HierarchyStrategy,
    StiffnessStrategy,
    SubassemblyProvider,
    SubassemblyView,
)
from src.subassembly.results import SubHierarchy
from src.subassembly.stiffness import lowest_stiffness, total_stiffness
from src.subassembly.subassembly import Subassembly, UnsupportedGeometryError

__all__ = [
    'HierarchyStrategy', 'StiffnessStrategy', 'SubHierarchy', 'Subassembly', 'SubassemblyFactory',
    'SubassemblyProvider', 'SubassemblyView', 'UnsupportedGeometryError', 'average_hierarchy',
    'find_weakest', 'flip_direction', 'lowest_hierarchy', 'lowest_stiffness', 'total_hierarchy',
    'total_stiffness'
]
