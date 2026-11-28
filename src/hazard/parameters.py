"""
Site parameters of the NTC2018 spectra.

Frozen dataclass `NTC2018HazardParameters`: ag [g], F0 [-], Tc* [s], use class, nominal life [years],
soil and topographic categories.

Changes from Michele's original implementation (commit 1a29efe):
- New module: the spectra took the pydantic `NTC2018HazardInput` directly; they now take this
  plain dataclass, built from the validated input by `src.io.mappers.to_hazard_parameters`, so
  `src.hazard` no longer depends on the validation layer.
"""
from dataclasses import dataclass

from src.enums import ImportanceClass, LifeTime, SoilCategory, TopographicCategory


@dataclass(frozen=True)
class NTC2018HazardParameters:
    """
    Site parameters of the NTC2018 spectra

    Attributes:
        ag (float): reference peak ground acceleration on rock [g]
        F0 (float): maximum amplification of the horizontal spectrum [-]
        Tc_star (float): reference period at the start of the constant velocity range [s]
        Cu (ImportanceClass): coefficient of use of the building
        Vn (LifeTime): nominal life of the building [years]
        soil_category (SoilCategory): subsoil category
        topographic_category (TopographicCategory): topographic category
    """
    ag                    : float
    F0                    : float
    Tc_star               : float
    Cu                    : ImportanceClass
    Vn                    : LifeTime
    soil_category         : SoilCategory
    topographic_category  : TopographicCategory
