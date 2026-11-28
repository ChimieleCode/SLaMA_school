"""
Validation of the analysis file (`analysis.yaml`): where the structural data and the results are,
and every option of the analysis (algorithms, mechanism, joint parameters).

Contains the algorithm enums (`MomentCurvatureAlg`, `ShearFormula`, `DomainMNAlg`, `SubHyerarchyAlg`,
`SubStiffnessAlg`), the option blocks (`SectionOptions`, `SubassemblyOptions`, `JointOptions`, ...),
`AnalysisOptions` and `AnalysisFileInput`. Joint rotations are in rad. Unknown keys are errors.

Changes from Michele's original implementation (commit 1a29efe):
- New module: replaces `model/config.py` and the global YAML config file in `src/conf/`, which were read
  at import time from a repo-relative path; the options are now per analysis and all optional.
- The algorithm enums moved here from `model/config.py`; the mechanism is an option (`MechanismType`)
  and the push direction a new one (`PushDirection`).
- Joint options are renamed and grouped: `tension_kj_values` -> `joints.tension_kj`,
  `external_node_rotation`/`internal_node_rotation` -> `joints.rotations`, `element_settings` ->
  `sections`, `subassembly_settings` -> `subassembly`; the unused `base` coefficient is dropped.
- Frozen models that forbid unknown keys, and check that the ultimate rotation exceeds the yielding one.
- Defaults reproduce the values of the original YAML config.
"""
from enum import Enum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.enums import MechanismType

# -------------------------------------------------------------------------------------------------
# Option enums
# -------------------------------------------------------------------------------------------------


class MomentCurvatureAlg(str, Enum):
    """Algorithm of the moment-curvature analysis of a section"""
    StressBlock = 'stress_block'


class ShearFormula(str, Enum):
    """Formulation of the shear capacity"""
    NTC2018 = 'NTC2018'
    NZSEE2017 = 'NZSEE2017'


class DomainMNAlg(str, Enum):
    """Algorithm that builds the moment-axial load domain of a section"""
    FourPoints = 'four_points'


class SubHyerarchyAlg(str, Enum):
    """Algorithm of the strength hierarchy of a subassembly"""
    Total = 'tot'
    Average = 'avg'
    Lowest = 'low'


class SubStiffnessAlg(str, Enum):
    """Algorithm of the equivalent stiffness of a subassembly"""
    Average = 'avg'
    Lowest = 'low'


class PushDirection(str, Enum):
    """Direction of the lateral push"""
    Positive = 'positive'
    Negative = 'negative'


class AnalysisKind(str, Enum):
    """Kind of structural data the analysis file points to, which selects the entry point"""
    MultiFrame = 'multiframe'
    SingleFrame = 'single_frame'


class _Strict(BaseModel):
    """Base of the analysis models: frozen, and unknown keys are errors so typos fail loudly"""
    model_config = ConfigDict(frozen=True, extra='forbid')


# -------------------------------------------------------------------------------------------------
# Analysis options
# -------------------------------------------------------------------------------------------------


class SectionOptions(_Strict):
    """Algorithms of the section analysis (`analysis.sections`)"""
    moment_curvature: MomentCurvatureAlg = MomentCurvatureAlg.StressBlock
    mn_domain: DomainMNAlg = DomainMNAlg.FourPoints
    shear: ShearFormula = ShearFormula.NZSEE2017


class SubassemblyOptions(_Strict):
    """Algorithms of the subassembly analysis (`analysis.subassembly`)"""
    hierarchy: SubHyerarchyAlg = SubHyerarchyAlg.Average
    stiffness: SubStiffnessAlg = SubStiffnessAlg.Average


class TensionKj(_Strict):
    """Joint principal tensile stress coefficients kj [-] of each node type (`analysis.joints.tension_kj`)"""
    internal: float = Field(default=0.8, gt=0)
    external: float = Field(default=0.42, gt=0)
    top_internal: float = Field(default=0.42, gt=0)
    top_external: float = Field(default=0.42, gt=0)


class JointRotations(_Strict):
    """Yielding and ultimate rotations [rad] of a joint"""
    yielding: float = Field(gt=0)
    ultimate: float = Field(gt=0)

    @model_validator(mode='after')
    def ultimate_beyond_yielding(self) -> Self:
        """Checks that the ultimate rotation is larger than the yielding one"""
        if self.ultimate <= self.yielding:
            raise ValueError('ultimate rotation must be larger than the yielding rotation')
        return self


class JointRotationOptions(_Strict):
    """Joint rotations by node kind (`analysis.joints.rotations`); external also rules the column bases"""
    internal: JointRotations = JointRotations(yielding=0.0075, ultimate=0.015)
    external: JointRotations = JointRotations(yielding=0.005, ultimate=0.01)


class JointOptions(_Strict):
    """Beam-column joint (panel zone) parameters (`analysis.joints`)"""
    tension_kj: TensionKj = TensionKj()
    compression_kj: float = Field(default=0.6, gt=0)
    rotations: JointRotationOptions = JointRotationOptions()
    cracking_rotation: float = Field(default=0.0002, gt=0)


class AnalysisOptions(_Strict):
    """
    Every option of the analysis, `analysis` block of the analysis file. All keys are optional;
    the defaults reproduce the reference results of the repository.
    """
    mechanism: MechanismType = MechanismType.MixedSidesway
    direction: PushDirection = PushDirection.Positive
    sections: SectionOptions = SectionOptions()
    subassembly: SubassemblyOptions = SubassemblyOptions()
    joints: JointOptions = JointOptions()


# -------------------------------------------------------------------------------------------------
# Analysis file
# -------------------------------------------------------------------------------------------------


class OutputOptions(_Strict):
    """
    Where the results are written (`output` block of the analysis file); relative paths are
    relative to the folder of the analysis file

    Attributes:
        results (str): results JSON file
        subassemblies (str, optional): folder where one subassembly CSV per frame is written
    """
    results: str
    subassemblies: str | None = None


class AnalysisFileInput(_Strict):
    """
    Validator data model for the whole analysis file

    Keys validated: `kind` (`multiframe` for `main_multiframe.py`, `single_frame` for `main.py`;
    explicit so that a wrong entry point is reported before the data file is read), `input`
    (structural JSON file), `output` and `analysis` (optional, defaults to `AnalysisOptions()`).
    """
    kind: AnalysisKind
    input: str
    output: OutputOptions
    analysis: AnalysisOptions = AnalysisOptions()

    @field_validator('analysis', mode='before')
    @classmethod
    def empty_analysis_means_defaults(cls, value):
        """Accepts an empty `analysis:` key (YAML null) as the default options"""
        return {} if value is None else value
