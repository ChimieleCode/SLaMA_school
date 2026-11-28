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
from src.capacity.mixed_sway import mixed_sidesway
from src.capacity.protocols import SideswayMechanism
from src.elements.models import shear_interaction_moment_rotation
from src.elements.protocols import MomentRotationStrategy
from src.enums import MechanismType
from src.frame.delta_axial import gentile_delta_axial
from src.frame.protocols import DeltaAxialStrategy
from src.io.schemas.analysis import (
    AnalysisOptions,
    DomainMNAlg,
    MomentCurvatureAlg,
    ShearFormula,
    SubHyerarchyAlg,
    SubStiffnessAlg,
)
from src.joints import ColumnBaseJoint, JointModel, PrincipalStressJoint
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
}

SHEAR_MODELS: dict[ShearFormula, ShearStrategy] = {
    ShearFormula.NZSEE2017: nzsee2017_shear,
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
        return cls(
            moment_curvature=_resolve(MOMENT_CURVATURE_MODELS, options.sections.moment_curvature, 'moment_curvature'),
            mn_domain=_resolve(MN_DOMAIN_MODELS, options.sections.mn_domain, 'mn_domain'),
            shear=_resolve(SHEAR_MODELS, options.sections.shear, 'shear'),
            plastic_hinge=priestley_plastic_hinge,
            moment_rotation=shear_interaction_moment_rotation,
            joint=PrincipalStressJoint(
                kj_internal=kj.internal,
                kj_external=kj.external,
                kj_top_internal=kj.top_internal,
                kj_top_external=kj.top_external,
                compression_kj=joints.compression_kj,
                internal_rotations=(rotations.internal.yielding, rotations.internal.ultimate),
                external_rotations=external_rotations,
                cracking_rotation=joints.cracking_rotation
            ),
            base_joint=ColumnBaseJoint(
                rotations_limits=external_rotations,
                cracking_rotation=joints.cracking_rotation
            ),
            hierarchy=_resolve(HIERARCHY_MODELS, options.subassembly.hierarchy, 'hierarchy'),
            stiffness=_resolve(STIFFNESS_MODELS, options.subassembly.stiffness, 'stiffness'),
            delta_axial=gentile_delta_axial
        )
