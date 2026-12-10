"""
Validation of the `materials` key of the input file.

`SimpleConcreteInput` (`fc`, `E` in kPa; strains in -), `SimpleSteelInput` (`fy`, `fu`, `E` in kPa)
and `SimpleMaterialInput` that groups them.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `model/validation/material_validation.py`; keys and units documented.
- `name` also accepts `id` (`AliasChoices`), the key that the `Inputs/*.json` files use; the original
  required `name`, so the shipped inputs failed validation.
"""
from pydantic import AliasChoices, BaseModel, Field


class SimpleConcreteInput(BaseModel):
    """
    Data validator model of concrete with minimal parameters, `materials.concrete` of the input file

    Keys validated: `name` (or `id`), `fc` (compressive strength [kPa]), `E` (elastic modulus [kPa]),
    `epsilon_0` and `epsilon_u` (strains at peak stress and at ultimate [-]).
    """
    name        : str = Field(validation_alias=AliasChoices('name', 'id'))
    fc          : float
    E           : float
    epsilon_0   : float
    epsilon_u   : float

    class Config:
        frozen = True


class SimpleSteelInput(BaseModel):
    """
    Data validator model of steel with minimal parameters, `materials.steel` of the input file

    Keys validated: `name` (or `id`), `fy` (yield stress [kPa]), `fu` (ultimate stress [kPa]),
    `E` (elastic modulus [kPa]) and `epsilon_u` (ultimate strain [-]).
    """
    name        : str = Field(validation_alias=AliasChoices('name', 'id'))
    fy          : float
    fu          : float
    E           : float
    epsilon_u   : float

    class Config:
        frozen = True


class SimpleMaterialInput(BaseModel):
    """
    Input data validation for the `materials` key of the input file: `concrete` and `steel`
    """
    # a list of materials is allowed; each section picks one with `concrete_id` /
    # `steel_id` (the first of the list when the section names none)
    concrete    : SimpleConcreteInput | list[SimpleConcreteInput]
    steel       : SimpleSteelInput | list[SimpleSteelInput]
