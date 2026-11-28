"""
Sections available to a frame.

`FrameSections`: tuples of column and beam sections indexed by the tags of `FrameGeometry`.

Changes from Michele's original implementation (commit 1a29efe):
- New module: replaces `SectionCollection` (src/collections), a mutable list wrapper with add/get/reset
  methods, with an immutable value object.
"""

from dataclasses import dataclass

from src.sections.protocols import SectionModel


@dataclass(frozen=True)
class FrameSections:
    """
    Sections available to a frame; the tags of `FrameGeometry` index into these tuples
    """
    columns : tuple[SectionModel, ...]
    beams   : tuple[SectionModel, ...]
