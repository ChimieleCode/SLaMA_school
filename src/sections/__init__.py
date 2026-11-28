"""
RC section package: interfaces (`protocols`), results, the `RCSection` implementation and its `models`.

Re-exports the result value objects `MNDomain`, `MomentCurvature` and `ShearEnvelope`.

Changes from Michele's original implementation (commit 1a29efe):
- Replaces the `Section` ABC and the result dataclasses that lived here; the ABC became the Protocols in
  `protocols`, the results moved to `results` (now frozen) and the implementation to `rc_section`.
- `SectionCollection` (src/collections) was removed; frames receive plain tuples of sections.
"""
from src.sections.results import MNDomain, MomentCurvature, ShearEnvelope

__all__ = ['MNDomain', 'MomentCurvature', 'ShearEnvelope']
