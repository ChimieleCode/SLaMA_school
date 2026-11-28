"""
Moment-rotation strategies for frame elements.

Changes from Michele's original implementation (commit 1a29efe):
- New package: holds the moment-rotation algorithm extracted from `BasicElement`.
"""
from src.elements.models.shear_interaction import shear_interaction_moment_rotation

__all__ = ['shear_interaction_moment_rotation']
