"""
Validation of the `sections` key of the input file.

`BasicSectionInput` validates one reinforced concrete section (`h`, `b`, `cover`, `eq_bar_diameter`
in m; `As`, `As1`, `Ast` in m²; `s` in m) and `BasicSectionCollectionInput` the `columns` and `beams` lists.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `model/validation/section_model.py`; keys and units documented.
- `name` also accepts `id` (`AliasChoices`), the key that the `Inputs/*.json` files use; the original
  required `name`, so the shipped inputs failed validation. Uses `list[...]` instead of `typing.List`.
"""

from pydantic import AliasChoices, BaseModel, Field, field_validator


class BasicSectionInput(BaseModel):
    """
    Validator data model for a reinforced concrete section, one entry of `sections.columns` or
    `sections.beams` of the input file

    Keys validated: `name` (or `id`), `h` and `b` (depth and width [m]), `As` and `As1`
    (bottom and top longitudinal reinforcement area [m²]), `cover` [m], `eq_bar_diameter` [m],
    `Ast` (stirrup leg area [m²]), `s` (stirrup spacing [m]) and, optionally, `stirrup_hook_angle` [deg].
    """
    h               : float
    b               : float
    As              : float
    As1             : float
    cover           : float
    eq_bar_diameter : float
    Ast             : float
    s               : float
    name            : str = Field(validation_alias=AliasChoices('name', 'id'))
    # Optional: angle of the stirrup hooks [deg]; 90 or less makes the confinement ineffective
    # (NZSEE 2017 C5.5.2.1, p. C5-63; NTC 2018 Circolare C8.7.2.3.2). None: stirrups assumed closed
    stirrup_hook_angle : float | None = None
    # Optional: name of the concrete and of the steel of the section when `materials` holds lists
    concrete_id     : str | None = None
    steel_id        : str | None = None

    class Config:
        frozen = True


class BasicSectionCollectionInput(BaseModel):
    """
    Validator data model for the `sections` key of the input file: `columns` and `beams`, each a
    list of sections whose names must be unique within the list
    """
    columns : list[BasicSectionInput]
    beams   : list[BasicSectionInput]

    @field_validator('columns', 'beams')
    def section_name_no_duplicates(cls, value):
        """Checks that the section names of the list are unique"""
        section_name_set = set()
        for section in value:
            section_name_set.add(section.name)
        if len(section_name_set) != len(value):
            raise ValueError('different sections have the same name, the section name must be unique')
        return value
