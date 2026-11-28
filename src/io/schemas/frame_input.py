"""
Validation of one frame description: its geometry and loads, its sections and, for a
stand-alone frame file, its name and materials.

`Regular2DFrameInput` validates `L` and `H` [m], `m` [t], `loads` [kN], `columns` and `beams`;
`SingleFrameInput` adds `name`, `materials` and `sections` for the input of `main.py`.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `model/validation/frame_input.py`; keys and units documented, validators documented.
- The `m`, `loads`, `columns` and `beams` validators skip their check when `H` or `L` failed their own
  validation (they crashed with a `TypeError` on `len(None)`); the `H`/`L` error is reported instead.
- New `SingleFrameInput` (frozen, unknown keys rejected) for the single-frame file.
"""
from pydantic import BaseModel, ConfigDict, field_validator

from src.io.schemas.material_validation import SimpleMaterialInput
from src.io.schemas.section_model import BasicSectionCollectionInput


class Regular2DFrameInput(BaseModel):
    """
    Validator data model for the geometry and loads of a structural frame

    Keys validated: `L` (x coordinate of each vertical [m], starting from 0), `H` (z coordinate of
    each floor [m], ground floor excluded), `m` (mass of each floor [t]), `loads` (vertical load on
    each node [kN], ground nodes included), `columns` and `beams` (section tags per floor).
    The input is validated to make sure that the defined frame is consistent.
    """
    L       : list[float]
    H       : list[float]
    m       : list[float]
    loads   : list[float]
    columns : list[list[int]]
    beams   : list[list[int]]

    class Config:
        frozen = True

    @field_validator('H')
    def H_comulative_no_ground_floor(cls, value):
        """Drops a leading ground floor height and checks that the heights are increasing"""
        if abs(value[0]) <= 0.001:
            value = value[1:]
            print('H should not contain groung floor data, the script provided')
        if value != sorted(value):
            raise ValueError('must contain comulated height')
        return value
        # Verifica che 2 non siano uguali da implementare

    @field_validator('L')
    def L_comulative(cls, value):
        """Prepends the origin to the lengths when missing and checks that they are increasing"""
        if abs(value[0]) >= 0.001:
            value = [0.0] + value
            print('first lenght in L should be 0, the script provided')
        if value != sorted(value):
            raise ValueError('must contain comulated lenghts')
        return value

    @field_validator('m')
    def m_lenght_equal_to_H(cls, value, info):
        """Checks that there is one mass per floor"""
        # H is absent from info.data when its own validation failed: skip, the H error is reported
        if 'H' not in info.data:
            return value
        if len(value) != len(info.data.get('H')):
            raise ValueError('m and H must be the same lenght')
        return value

    @field_validator('loads')
    def loads_must_match_nodes(cls, value, info):
        """Checks that there is one load per node"""
        if 'H' not in info.data or 'L' not in info.data:
            return value
        nodes = (len(info.data.get('H')) + 1) * len(info.data.get('L'))
        if len(value) != nodes:
            raise ValueError(f'loads values must match number of nodes \nexpected: {nodes}, got: {len(value)}')
        return value
        # ignorare il piano terra e aggiungere 0 al pian terreno [0.] * len(values['L'])

    @field_validator('columns')
    def columns_number_check(cls, value, info):
        """Checks that there is one column tag per column of the frame"""
        if 'H' not in info.data or 'L' not in info.data:
            return value
        column_count = len(info.data.get('L')) * len(info.data.get('H'))
        if sum(len(floor) for floor in value) != column_count:
            raise ValueError('number of column tags does not match element count')
        return value

    @field_validator('beams')
    def beams_number_check(cls, value, info):
        """Checks that there is one beam tag per beam of the frame"""
        if 'H' not in info.data or 'L' not in info.data:
            return value
        beam_count = (len(info.data.get('L')) - 1) * len(info.data.get('H'))
        if sum(len(floor) for floor in value) != beam_count:
            raise ValueError('number of beam tags does not match element count')
        return value


class SingleFrameInput(Regular2DFrameInput):
    """
    Validator data model for a single-frame file (input of `main.py`)

    Keys validated: those of `Regular2DFrameInput`, `materials`, `sections` (`columns` and
    `beams`, whose tags index the section lists) and an optional `name` (label of the frame).
    Unknown keys are errors.
    """
    model_config = ConfigDict(frozen=True, extra='forbid')

    name      : str = 'frame'
    materials : SimpleMaterialInput
    sections  : BasicSectionCollectionInput
