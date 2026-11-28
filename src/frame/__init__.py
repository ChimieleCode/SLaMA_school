"""
Frame package: graph, geometry, sections, delta axial strategy and the regular frame with its builder function.

Re-exports `RegularFrame` and `build_regular_frame`.

Changes from Michele's original implementation (commit 1a29efe):
- Adds a module docstring and `__all__`; the `Protocols`, `geometry`, `sections` and `delta_axial` modules
  are new.
"""

from .regular_frame import RegularFrame, build_regular_frame

__all__ = ['RegularFrame', 'build_regular_frame']
