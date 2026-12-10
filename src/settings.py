"""
Composition root of the analysis: maps the configuration options to the strategy instances
and registers the sidesway mechanisms selectable by name.

`AnalysisSettings.from_options` builds, from the `AnalysisOptions` of an analysis file, the section,
element, joint, subassembly and delta-axial strategies that are injected in the model. `MECHANISMS`
maps each `MechanismType` to its `SideswayMechanism`; the `*_MODELS` registries map the algorithm options.

Changes from Michele's original implementation (commit 1a29efe):
- New module: at 1a29efe the global YAML config was parsed at import time by `subassembly.py` and
  `basic_section.py`
  and the algorithms were chosen inside them with `if` branches; the choice is now made once here and
  the strategy objects are passed to the constructors.
- Replaces `MechanismType.get_mechanism` of `main_multiframe.py` with the `MECHANISMS` registry, which holds
  the mechanism functions (the mixed ones with `functools.partial` for the shear interaction flag).
- Stateless strategies are registered as plain functions, not instances of empty classes.
- An option with no implementation (e.g. the NTC2018 shear formula) raises `NotImplementedError`
  naming the available ones.
"""
from dataclasses import dataclass
from enum import Enum
from functools import partial

from src.capacity.beam_sway import beam_sidesway
from src.capacity.column_sway import column_sidesway
from src.capacity.integrated_sway import integrated_sidesway
from src.capacity.mixed_sidesway_correctted import mixed_sidesway_sub_stiff
from src.capacity.mixed_sway import mixed_sidesway
from src.capacity.refined_sway import refined_sidesway
from src.capacity.protocols import SideswayMechanism
from src.elements.models import shear_interaction_moment_rotation
from src.elements.protocols import MomentRotationStrategy
from src.enums import MechanismType
from src.frame.delta_axial import gentile_delta_axial
from src.frame.protocols import DeltaAxialStrategy
from src.elements.models.code_moment_rotation import CodeMomentRotation
from src.io.schemas.analysis import (
    AnalysisOptions,
    BarBucklingAlg,
    ConfinementAlg,
    DomainMNAlg,
    JointBackbone,
    JointRotationReference,
    JointModelAlg,
    MomentCurvatureAlg,
    PlasticHingeAlg,
    ShearFormula,
    SubHyerarchyAlg,
    SubStiffnessAlg,
    YieldCurvatureAlg,
    YieldRotationAlg,
)
from src.joints import ColumnBaseJoint, JointModel
from src.joints.code_joints import KJ_EXTERIOR, KJ_INTERIOR, NZSEEJoint, RigidJoint
from src.sections.models.moment_curvature import AnalyticMNDomain, RCMomentCurvature
from src.sections.models.asce41_shear import asce41_shear
from src.sections.models.ntc2018_shear import ntc2018_shear
from src.sections.models.plastic_hinge import ReducedPlasticHinge, ntc2018_plastic_hinge
from src.sections.models import (
    four_points_mn_domain,
    nzsee2017_shear,
    priestley_plastic_hinge,
    stress_block_moment_curvature,
)
from src.sections.protocols import (
    MNDomainStrategy,
    MomentCurvatureStrategy,
    PlasticHingeStrategy,
    ShearStrategy,
)
from src.subassembly.hierarchy import (
    average_hierarchy,
    lowest_hierarchy,
    total_hierarchy,
)
from src.subassembly.protocols import HierarchyStrategy, StiffnessStrategy
from src.subassembly.stiffness import lowest_stiffness, total_stiffness

# Enum values without an implementation are left out on purpose: from_options reports them
MOMENT_CURVATURE_MODELS: dict[MomentCurvatureAlg, MomentCurvatureStrategy] = {
    MomentCurvatureAlg.StressBlock: stress_block_moment_curvature,
}

MN_DOMAIN_MODELS: dict[DomainMNAlg, MNDomainStrategy] = {
    DomainMNAlg.FourPoints: four_points_mn_domain,
    DomainMNAlg.Analytic: AnalyticMNDomain(),
}

SHEAR_MODELS: dict[ShearFormula, ShearStrategy] = {
    ShearFormula.NZSEE2017: nzsee2017_shear,
    ShearFormula.NTC2018: ntc2018_shear,
    ShearFormula.ASCE41: asce41_shear,
}

PLASTIC_HINGE_MODELS: dict[PlasticHingeAlg, PlasticHingeStrategy] = {
    PlasticHingeAlg.NZSEE: priestley_plastic_hinge,
    PlasticHingeAlg.NTC2018: ntc2018_plastic_hinge,
}

HIERARCHY_MODELS: dict[SubHyerarchyAlg, HierarchyStrategy] = {
    SubHyerarchyAlg.Total: total_hierarchy,
    SubHyerarchyAlg.Average: average_hierarchy,
    SubHyerarchyAlg.Lowest: lowest_hierarchy,
}

STIFFNESS_MODELS: dict[SubStiffnessAlg, StiffnessStrategy] = {
    SubStiffnessAlg.Average: total_stiffness,
    SubStiffnessAlg.Lowest: lowest_stiffness,
}

# Mechanisms selectable with `analysis.mechanism`
MECHANISMS: dict[MechanismType, SideswayMechanism] = {
    MechanismType.MixedSidesway: partial(mixed_sidesway, consider_shear_interaction=True),
    MechanismType.NoShearSway: partial(mixed_sidesway, consider_shear_interaction=False),
    MechanismType.ColumnSidesway: column_sidesway,
    MechanismType.BeamSidesway: beam_sidesway,
    MechanismType.RefinedSidesway: refined_sidesway,
    # SLaMA_stiffness, Matteoni, Pedone, D'Amore & Pampanin (2023), COMPDYN, Sec. 3.2: yield point from the
    # subassembly stiffness
    MechanismType.SubStiffnessSidesway: mixed_sidesway_sub_stiff,
    # SLaMA_integrated: SLaMA_stiffness yield point, Gentile et al. (2021) shape (from 5 floors), Column-Sway of
    # the soft storeys
    MechanismType.IntegratedSidesway: integrated_sidesway,
}


def _resolve[K: Enum, V](registry: dict[K, V], option: K, concern: str) -> V:
    """
    Looks up the implementation of a configuration option

    Args:
        registry (dict[K, V]): implementations by option
        option (K): option read from the configuration
        concern (str): name of the configuration key, for the error message

    Returns:
        V: the implementation registered for the option

    Raises:
        NotImplementedError: the option is valid but has no implementation
    """
    try:
        return registry[option]
    except KeyError:
        raise NotImplementedError(
            f'{concern} option {option!r} has no implementation; available: {[k.value for k in registry]}'
        ) from None


@dataclass(frozen=True)
class AnalysisSettings:
    """
    Strategy instances used by the analysis, built once at the composition root

    Attributes:
        moment_curvature, mn_domain, shear, plastic_hinge: section strategies
        moment_rotation: element moment-rotation strategy
        joint, base_joint: joint models of the upper nodes and of the column bases
        hierarchy, stiffness: subassembly strategies
        delta_axial: strategy that computes the axial load change of the columns
    """
    moment_curvature: MomentCurvatureStrategy
    mn_domain: MNDomainStrategy
    shear: ShearStrategy
    plastic_hinge: PlasticHingeStrategy
    moment_rotation: MomentRotationStrategy
    joint: JointModel
    base_joint: JointModel
    hierarchy: HierarchyStrategy
    stiffness: StiffnessStrategy
    delta_axial: DeltaAxialStrategy
    # column strategies (confined core) and beam flange factor
    column_moment_curvature: MomentCurvatureStrategy | None = None
    column_mn_domain: MNDomainStrategy | None = None
    beam_negative_moment_factor: float = 1.0

    @classmethod
    def from_options(cls, options: AnalysisOptions) -> 'AnalysisSettings':
        """
        Builds the strategies selected by the analysis options

        Args:
            options (AnalysisOptions): `analysis` block of the analysis file

        Returns:
            AnalysisSettings: strategy instances to inject in sections, elements, joints and subassemblies

        Raises:
            NotImplementedError: an algorithm option has no implementation
        """
        joints = options.joints
        kj = joints.tension_kj
        rotations = joints.rotations
        external_rotations = (rotations.external.yielding, rotations.external.ultimate)
        internal_rotations = (rotations.internal.yielding, rotations.internal.ultimate)
        sec = options.sections

        # moment-curvature and M-N domain: the confinement applies to the column cores only
        moment_curvature = _resolve(MOMENT_CURVATURE_MODELS, sec.moment_curvature, 'moment_curvature')
        mn_domain = _resolve(MN_DOMAIN_MODELS, sec.mn_domain, 'mn_domain')
        column_moment_curvature, column_mn_domain = moment_curvature, mn_domain
        beam_confinement = sec.confinement.value if sec.confine_beams else 'unconfined'
        if sec.yield_curvature is not YieldCurvatureAlg.FirstYield or sec.confinement is not ConfinementAlg.Unconfined:
            moment_curvature = RCMomentCurvature(beam_confinement, sec.yield_curvature.value)
            column_moment_curvature = RCMomentCurvature(sec.confinement.value, sec.yield_curvature.value)
        if sec.mn_domain is DomainMNAlg.Analytic:
            mn_domain = AnalyticMNDomain(beam_confinement)
            column_mn_domain = AnalyticMNDomain(sec.confinement.value)

        plastic_hinge = PLASTIC_HINGE_MODELS[sec.plastic_hinge]
        if sec.hinge_reduction:
            plastic_hinge = ReducedPlasticHinge(plastic_hinge)

        # original moment-rotation (`shear_interaction_moment_rotation`) unless an option needs the extended one
        moment_rotation = shear_interaction_moment_rotation
        if (sec.yield_rotation is not YieldRotationAlg.NZSEE or sec.bar_buckling is not BarBucklingAlg.No
                or sec.shear in (ShearFormula.NTC2018, ShearFormula.ASCE41)):
            moment_rotation = CodeMomentRotation(sec.yield_rotation.value, sec.bar_buckling.value)

        if joints.model is JointModelAlg.Rigid:
            joint = RigidJoint(internal_rotations=internal_rotations, external_rotations=external_rotations,
                               cracking_rotation=joints.cracking_rotation,
                               allow_unequal_beams=joints.unequal_beam_depths,
                               bilinear_backbone=joints.backbone is JointBackbone.Bilinear,
                               panel_rotations=joints.rotation_reference is JointRotationReference.Panel)
        else:                                     # JointModelAlg.NZSEE
            kj_ext = KJ_EXTERIOR[joints.exterior_anchorage.value]
            joint = NZSEEJoint(
                # top joints keep the coefficients of `tension_kj` (0.42, Priestley 1997 in Pampanin et al. 2002)
                kj_internal=KJ_INTERIOR, kj_external=kj_ext, kj_top_internal=kj.top_internal,
                kj_top_external=kj.top_external,
                compression_kj=joints.compression_kj, internal_rotations=internal_rotations,
                external_rotations=external_rotations, cracking_rotation=joints.cracking_rotation,
                ash=joints.stirrups.ash, fyh=joints.stirrups.fyh or 0.0,
                allow_unequal_beams=joints.unequal_beam_depths,
                bilinear_backbone=joints.backbone is JointBackbone.Bilinear,
                panel_rotations=joints.rotation_reference is JointRotationReference.Panel
            )
        return cls(
            moment_curvature=moment_curvature,
            mn_domain=mn_domain,
            shear=_resolve(SHEAR_MODELS, sec.shear, 'shear'),
            plastic_hinge=plastic_hinge,
            moment_rotation=moment_rotation,
            joint=joint,
            base_joint=ColumnBaseJoint(
                rotations_limits=external_rotations,
                cracking_rotation=joints.cracking_rotation
            ),
            hierarchy=_resolve(HIERARCHY_MODELS, options.subassembly.hierarchy, 'hierarchy'),
            stiffness=_resolve(STIFFNESS_MODELS, options.subassembly.stiffness, 'stiffness'),
            delta_axial=gentile_delta_axial,
            column_moment_curvature=column_moment_curvature,
            column_mn_domain=column_mn_domain,
            beam_negative_moment_factor=sec.beam_flange.factor if sec.beam_flange.enabled else 1.0
        )
