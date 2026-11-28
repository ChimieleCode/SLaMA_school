"""
Validation of the whole building file `Inputs/<tag>.json` (input of `main_multiframe.py`).

`MultiFrameInput` validates `tag`, `materials`, `sections`, `frames` (`FrameGrid`: lists of
`[frame, count]` pairs for main and cross frames) and `masses` [t].

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `model/validation/input_validation.py`; imports point to `src.io.schemas`.
  Fields unchanged, keys documented.
"""
from pydantic import BaseModel

from src.io.schemas.frame_input import Regular2DFrameInput
from src.io.schemas.material_validation import SimpleMaterialInput
from src.io.schemas.section_model import BasicSectionCollectionInput


class FrameGrid(BaseModel):
    """
    Validator data model for the `frames` key of the input file

    Keys validated: `main_frames` and `cross_frames`, each a list of `[frame, count]` pairs where
    `count` is the number of identical frames. `cross_frames` may be empty.
    """
    main_frames: list[tuple[Regular2DFrameInput, int]]
    cross_frames: list[tuple[Regular2DFrameInput, int]]


class MultiFrameInput(BaseModel):
    """
    Validator data model for the multi-frame input file

    Keys validated: `tag` (integer identifier of the building), `materials` and `sections` (shared
    by every frame), `frames` and `masses` (mass of each floor of the building [t]).
    """
    tag: int
    materials: SimpleMaterialInput
    sections: BasicSectionCollectionInput
    frames: FrameGrid
    masses: list[float]


    class Config:
        frozen = True
