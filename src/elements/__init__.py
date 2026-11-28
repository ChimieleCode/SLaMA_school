"""
Frame elements package: member interfaces (`protocols`), results, `FrameElement` and its `models`.

Re-exports `End` (member end I/J) and the `MomentRotation` result.

Changes from Michele's original implementation (commit 1a29efe):
- Replaces the `Element` ABC and the `MomentRotation` dataclass that lived here: the ABC became the
  Protocols in `protocols`, `MomentRotation` moved to `results` (now frozen), the implementation to
  `frame_element`.
- `ElementCollection` (src/collections) was removed; its `@cache` on `add_column`/`add_beam` returned
  stale elements after `reset`.
"""
from src.elements.protocols import End
from src.elements.results import MomentRotation

__all__ = ['End', 'MomentRotation']
