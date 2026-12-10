"""
Enumerations shared by the analysis.

Node and element types, push `Direction` (+1/-1), failure types, section roles, NTC2018 categories
(use class, soil, topography, nominal life), `RiskClass` and the selectable `MechanismType`.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `model/enums.py`; members and values unchanged, docstrings added and quotes
  normalised to single quotes.
- New `MechanismType` (moved from `main_multiframe.py`, without its `get_mechanism` method, which is
  now the `MECHANISMS` registry in `src/settings.py`).
"""
from enum import Enum, auto


class NodeType(str, Enum):
    """Position of a beam-column joint in the frame, which sets its tension coefficient and rotations"""

    Internal    = 'internal'
    External    = 'external'
    TopInternal = 'top_internal'
    TopExternal = 'top_external'
    Base        = 'base'


class Direction(int, Enum):
    """Direction of the push: the sign applied to the lateral force"""

    Positive    = 1
    Negative    = -1


class FailureType(int, Enum):
    """Failure mode of an element, ordered from the most ductile"""

    ShearDuctile = 0
    ShearFragile = 1
    Moment       = 2


class SectionType(Enum):
    """Role of a reinforced concrete section in the frame"""

    Beam   = auto()
    Column = auto()


class ElementType(str, Enum):
    """Part of a subassembly (or kind of element) that can govern its capacity"""

    Joint       = 'joint'
    Beam        = 'beam'
    Column      = 'column'
    AboveColumn = 'abovecolumn'
    BelowColumn = 'belowcolumn'
    LeftBeam    = 'leftbeam'
    RightBeam   = 'rightbeam'


class ImportanceClass(float, Enum):
    """NTC2018 building use class, valued by its coefficient of use Cu [-]"""

    CuI     = 0.7
    CuII    = 1.
    CuIII   = 1.5
    CuIV    = 2


class SoilCategory(str, Enum):
    """NTC2018 subsoil category"""

    SoilA = 'A'
    SoilB = 'B'
    SoilC = 'C'
    SoilD = 'D'
    SoilE = 'E'


class TopographicCategory(str, Enum):
    """NTC2018 topographic category"""

    CatT1 = 'T1'
    CatT2 = 'T2'
    CatT3 = 'T3'
    CatT4 = 'T4'


class LifeTime(int, Enum):
    """Nominal life Vn of the building [years]"""

    value1 = 10
    value2 = 50
    value3 = 100


class RiskClass(str, Enum):
    """
    Seismic risk class, from A+ (lowest risk) to G; comparisons follow the string order
    (the space in front of the A+ is needed to have a sorted scale)
    """
    Ap = ' A+'
    A  = 'A'
    B  = 'B'
    C  = 'C'
    D  = 'D'
    E  = 'E'
    F  = 'F'
    G  = 'G'


class MechanismType(Enum):
    """Sidesway mechanism selectable from the command line, valued by its CLI name"""

    MixedSidesway  = 'mixed_sidesway'
    NoShearSway    = 'no_shear_sidesway'
    ColumnSidesway = 'column_sidesway'
    BeamSidesway   = 'beam_sidesway'
    RefinedSidesway = 'refined_sidesway'   # SLaMA_refined, Gentile et al. (2021)
    SubStiffnessSidesway = 'sub_stiffness_sidesway'   # SLaMA_stiffness, Matteoni et al. (2023), Sec. 3.2
    IntegratedSidesway = 'integrated_sidesway'   # SLaMA_integrated: SLaMA_stiffness yield + Gentile (2021) shape
