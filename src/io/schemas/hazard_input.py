"""
Validation of the NTC2018 site parameters.

`NTC2018HazardInput` validates `ag` [g], `F0`, `Tc_star` [s], `Cu`, `Vn` [years] and the soil and
topographic categories.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `model/validation/hazard_input.py`; enums imported from `src.enums`; fields unchanged,
  docstring added.
"""
from pydantic import BaseModel

from src.enums import ImportanceClass, LifeTime, SoilCategory, TopographicCategory


class NTC2018HazardInput(BaseModel):
    """
    Validator data model for the NTC2018 site parameters: `ag` (peak ground acceleration [g]),
    `F0` (spectrum amplification [-]), `Tc_star` [s], `Cu` (use coefficient), `Vn` (nominal life
    [years]), `soil_category` and `topographic_category`
    """
    ag                    : float
    F0                    : float
    Tc_star               : float
    Cu                    : ImportanceClass
    Vn                    : LifeTime
    soil_category         : SoilCategory
    topographic_category  : TopographicCategory
