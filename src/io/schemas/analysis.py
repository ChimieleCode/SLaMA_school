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
    NTC2018 = 'NTC2018'        # NTC 2018 Circolare 2019 C8.7.2.3.5 (cyclic, rotation ductility)
    NZSEE2017 = 'NZSEE2017'    # NZSEE 2017 C5.5.2.3, Eqs. C5.24-C5.35 (curvature ductility)
    ASCE41 = 'ASCE41'          # ASCE 41-13 Eq. 10-3 (columns) and 10.3.4 / ACI 318 (beams)


class DomainMNAlg(str, Enum):
    """Algorithm that builds the moment-axial load domain of a section"""
    Analytic = 'analytic'      # default: capacity point at 41 axial loads, same model as the moment-curvature
    # four points A-D joined by straight lines (original model): below the analytic domain between the points,
    # most at high axial loads. Kept as an option, e.g. to reproduce the results of the original model
    FourPoints = 'four_points'


class ConfinementAlg(str, Enum):
    """Concrete of the column cores"""
    Unconfined = 'unconfined'  # stress block at ec_u (original model)
    Confined = 'confined'      # Mander et al. (1988) core whenever there are stirrups
    Auto = 'auto'              # confined only if NZSEE 2017 p. C5-63 allows it


class YieldCurvatureAlg(str, Enum):
    """Yield curvature of the bilinear moment-curvature"""
    FirstYield = 'first_yield' # first yield of the tension steel, NZSEE 2017 Eq. C5.2 (original model)
    NZSEE = 'nzsee'            # 2.0 ey / h at the probable moment, NZSEE 2017 Eq. C5.3 and Fig. C5.7


class YieldRotationAlg(str, Enum):
    """Chord rotation at yielding"""
    NZSEE = 'nzsee'            # phi_y Lc / 3, NZSEE 2017 Eq. C5.13 (original model)
    NTC2018 = 'ntc2018'        # NTC 2018 Circolare Eq. C8.7.2.7a


class PlasticHingeAlg(str, Enum):
    """Plastic hinge length"""
    NZSEE = 'nzsee'            # k Lc + 0.022 fy db, NZSEE 2017 Eqs. C5.19-C5.20 (original model)
    NTC2018 = 'ntc2018'        # NTC 2018 Circolare Eqs. C8.7.2.5-C8.7.2.6 (gamma_el = 1)


class BarBucklingAlg(str, Enum):
    """Limit of the column rotation for bar buckling"""
    No = 'none'
    NZSEE = 'nzsee'            # NZSEE 2017 Eq. C5.11 (Berry & Eberhard 2005)


class JointBackbone(str, Enum):
    """Moment-rotation backbone of the joint, used by the SLaMA subassembly stiffness and by the OpenSees spring"""
    # cracking point at `cracking_rotation` (Pampanin, Calvi & Moratti 2002, Fig. 8), then yield and ultimate
    Trilinear = 'trilinear'
    # elastic-perfectly plastic, secant to the joint yield rotation: the same idealisation the SLaMA uses for
    # beams and columns (yield moment / yield rotation), so that SLaMA and OpenSees share the joint model
    Bilinear = 'bilinear'


class JointRotationReference(str, Enum):
    """Meaning of the joint yield and ultimate rotations (`joints.rotations`) in the SLaMA hierarchy"""
    # subassembly drift (original implementation)
    Drift = 'drift'
    # joint shear deformation of the panel (Pampanin, Magenes & Carr 2003, Sec. 4 and Fig. 16); the subassembly
    # drift adds the elastic rotation of beams and columns (Eq. 2)
    Panel = 'panel'


class JointModelAlg(str, Enum):
    """Model of the beam-column joints"""
    NZSEE = 'nzsee'                        # NZSEE 2017 Eqs. C5.37-C5.40, kj from the anchorage detail
    Rigid = 'rigid'                        # High-Code: the joints never govern


class ExteriorAnchorage(str, Enum):
    """Anchorage of the beam bars in exterior joints, NZSEE 2017 C5.5.3.1 (kj = 0.4, 0.3, 0.2)"""
    BentIn = 'bent_in'               # deformed bars, hooks bent into the joint core
    BentAway = 'bent_away'           # deformed bars, hooks bent away from the joint core
    PlainHooked = 'plain_hooked'     # plain round bars with end hooks


class SubHyerarchyAlg(str, Enum):
    """Algorithm of the strength hierarchy of a subassembly"""
    # Moment: 'avg' and 'tot' sum the beams / columns of the node (as Gentile et al. 2021 Tab. 2 and the
    # OpenSees model); 'low' takes the single weakest element (one beam only at interior nodes). Ultimate
    # rotation: lowest of the group for 'avg' and 'tot'; they differ only in the yield rotation (mean vs
    # lowest). With SLaMA_integrated and SLaMA_stiffness the subassembly yields at M / K_sub (Matteoni et al.
    # 2023), so the hierarchy yield rotation does not enter the curve; it enters the classical mixed sidesway
    # and `stiffness: low`, where 'tot' (lowest) is the conservative choice.
    Total = 'tot'
    Average = 'avg'              # default
    Lowest = 'low'               # SLaMA-School (Pedone et al. 2022)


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


class FlangeOptions(_Strict):
    """
    Flange effect of the slab on the negative moment of the beams (`analysis.sections.beam_flange`):
    when enabled, the negative yielding and capacity moments of the beams are multiplied by `factor`
    (1.3 as in Gentile et al. 2021; NZSEE 2017 C5.5.2.1 suggests 1.5 as a first approximation)
    """
    enabled: bool = False
    factor: float = Field(default=1.3, ge=1.0)


class SectionOptions(_Strict):
    """Algorithms of the section and element analysis (`analysis.sections`)"""
    moment_curvature: MomentCurvatureAlg = MomentCurvatureAlg.StressBlock
    mn_domain: DomainMNAlg = DomainMNAlg.Analytic   # 'four_points' reproduces the original model
    shear: ShearFormula = ShearFormula.NZSEE2017
    confinement: ConfinementAlg = ConfinementAlg.Unconfined
    confine_beams: bool = False        # apply the confinement option to the beams too (e.g. Gentile et al. 2021)
    yield_curvature: YieldCurvatureAlg = YieldCurvatureAlg.FirstYield
    yield_rotation: YieldRotationAlg = YieldRotationAlg.NZSEE
    plastic_hinge: PlasticHingeAlg = PlasticHingeAlg.NZSEE
    hinge_reduction: bool = False      # NZSEE 2017 p. C5-68: Lp / 5 (plain bars, low rho_l, cold joints)
    bar_buckling: BarBucklingAlg = BarBucklingAlg.No
    beam_flange: FlangeOptions = FlangeOptions()


class SubassemblyOptions(_Strict):
    """Algorithms of the subassembly analysis (`analysis.subassembly`)"""
    hierarchy: SubHyerarchyAlg = SubHyerarchyAlg.Average
    stiffness: SubStiffnessAlg = SubStiffnessAlg.Average


class TensionKj(_Strict):
    """
    Principal tensile stress coefficients kj [-] of the roof joints (`analysis.joints.tension_kj`): 0.42, peak of
    Priestley's (1997) curve for tee and knee joints in Pampanin, Calvi & Moratti (2002). Interior joints of the
    other floors take 0.8 and exterior joints the value of their anchorage detail (NZSEE 2017 C5.5.3.1).
    """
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


class JointStirrups(_Strict):
    """Horizontal stirrups of the joints (`analysis.joints.stirrups`), used by the NZSEE model"""
    ash: float = Field(default=0.0, ge=0)      # total area in the direction of the shear [m2]
    fyh: float | None = Field(default=None, gt=0)   # yield strength [kPa]; None: steel of the frame


class JointOptions(_Strict):
    """Beam-column joint (panel zone) parameters (`analysis.joints`)"""
    model: JointModelAlg = JointModelAlg.NZSEE
    # interior nodes with beams of different depth: False raises an error (original behaviour); True
    # uses the larger beam height and the smaller effective depth in the joint model
    unequal_beam_depths: bool = False
    exterior_anchorage: ExteriorAnchorage = ExteriorAnchorage.PlainHooked
    stirrups: JointStirrups = JointStirrups()
    tension_kj: TensionKj = TensionKj()
    compression_kj: float = Field(default=0.6, gt=0)
    rotations: JointRotationOptions = JointRotationOptions()
    # joint shear deformation at first diagonal cracking: about 0.0002 rad on the curves of Priestley (1997)
    # in Pampanin, Calvi & Moratti (2002) Fig. 8
    cracking_rotation: float = Field(default=0.0002, gt=0)
    # joint backbone shared by the SLaMA subassembly stiffness (sub_stiffness_sidesway) and OpenSees
    backbone: JointBackbone = JointBackbone.Trilinear
    # meaning of `rotations` in the SLaMA hierarchy (the OpenSees spring always reads them as panel rotations)
    rotation_reference: JointRotationReference = JointRotationReference.Drift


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
