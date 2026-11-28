"""
Beam-column joint models package.

Re-exports `ColumnBaseJoint`, `PrincipalStressJoint` and the `JointModel` Protocol.

Changes from Michele's original implementation (commit 1a29efe):
- New package: the joint logic lived in `Subassembly` (src/subassembly.py) and read the config at import.
"""

from src.joints.column_base import ColumnBaseJoint
from src.joints.principal_stress import PrincipalStressJoint
from src.joints.protocols import JointModel

__all__ = ['ColumnBaseJoint', 'JointModel', 'PrincipalStressJoint']
