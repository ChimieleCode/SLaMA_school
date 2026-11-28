"""
Pydantic models that validate the analysis file and the structural JSON files.

Re-exports the models of `analysis`, `frame_input`, `hazard_input`, `input_validation`,
`material_validation` and `section_model`.

Changes from Michele's original implementation (commit 1a29efe):
- Replaces `model/validation`, whose `__init__` exported nothing (so `src.hazard` and `main.py`
  could not import the validators); this package exports every model.
- Adds the analysis file models (`AnalysisFileInput`, `AnalysisKind`, `AnalysisOptions`,
  `OutputOptions`) and `SingleFrameInput`.
"""
from src.io.schemas.analysis import (
    AnalysisFileInput,
    AnalysisKind,
    AnalysisOptions,
    OutputOptions,
)
from src.io.schemas.frame_input import Regular2DFrameInput, SingleFrameInput
from src.io.schemas.hazard_input import NTC2018HazardInput
from src.io.schemas.input_validation import FrameGrid, MultiFrameInput
from src.io.schemas.material_validation import (
    SimpleConcreteInput,
    SimpleMaterialInput,
    SimpleSteelInput,
)
from src.io.schemas.section_model import (
    BasicSectionCollectionInput,
    BasicSectionInput,
)

__all__ = [
    'AnalysisFileInput', 'AnalysisKind', 'AnalysisOptions', 'BasicSectionCollectionInput',
    'BasicSectionInput', 'FrameGrid', 'MultiFrameInput', 'NTC2018HazardInput', 'OutputOptions',
    'Regular2DFrameInput', 'SimpleConcreteInput', 'SimpleMaterialInput', 'SimpleSteelInput',
    'SingleFrameInput',
]
