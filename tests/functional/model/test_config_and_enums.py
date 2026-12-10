"""
Tests of the analysis options, the strategies they select and the shared enums.

Added before the refactor as a regression net (commit 23d2015); changes since:
- Replaces the tests of `model/config.py` and `config.yaml` by tests of `AnalysisOptions`
  (defaults, unknown keys, partial options) and `AnalysisSettings.from_options`; `MechanismType` added.
"""
import unittest

from pydantic import ValidationError

from src.enums import (
    Direction,
    ElementType,
    FailureType,
    ImportanceClass,
    LifeTime,
    MechanismType,
    NodeType,
    RiskClass,
    SectionType,
    SoilCategory,
    TopographicCategory,
)
from src.io.schemas import AnalysisOptions, analysis
from src.settings import AnalysisSettings
from src.subassembly import lowest_hierarchy, lowest_stiffness


class AnalysisOptionsTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.options = AnalysisOptions()

    def test_default_algorithm_choices(self):
        self.assertIs(self.options.mechanism, MechanismType.MixedSidesway)
        self.assertIs(self.options.direction, analysis.PushDirection.Positive)
        self.assertIs(self.options.sections.moment_curvature, analysis.MomentCurvatureAlg.StressBlock)
        self.assertIs(self.options.sections.shear, analysis.ShearFormula.NZSEE2017)
        self.assertIs(self.options.sections.mn_domain, analysis.DomainMNAlg.Analytic)
        self.assertIs(self.options.subassembly.hierarchy, analysis.SubHyerarchyAlg.Average)
        self.assertIs(self.options.subassembly.stiffness, analysis.SubStiffnessAlg.Average)

    def test_joint_tension_factors(self):
        kj = self.options.joints.tension_kj
        self.assertEqual((kj.top_internal, kj.top_external), (0.42, 0.42))
        self.assertIs(self.options.joints.model, analysis.JointModelAlg.NZSEE)
        self.assertIs(self.options.joints.exterior_anchorage, analysis.ExteriorAnchorage.PlainHooked)

    def test_node_rotation_limits(self):
        rotations = self.options.joints.rotations
        self.assertEqual((rotations.external.yielding, rotations.external.ultimate), (0.005, 0.01))
        self.assertEqual((rotations.internal.yielding, rotations.internal.ultimate), (0.0075, 0.015))

    def test_compression_and_cracking_constants(self):
        self.assertEqual(self.options.joints.compression_kj, 0.6)
        self.assertEqual(self.options.joints.cracking_rotation, 0.0002)

    def test_unknown_algorithm_is_rejected(self):
        with self.assertRaises(ValidationError):
            AnalysisOptions(sections={'moment_curvature': 'nope'})

    def test_unknown_keys_are_rejected_with_their_name(self):
        with self.assertRaisesRegex(ValidationError, 'mechanizm'):
            AnalysisOptions(mechanizm='beam_sidesway')
        with self.assertRaisesRegex(ValidationError, 'tension_kj_values'):
            AnalysisOptions(joints={'tension_kj_values': {}})

    def test_partial_options_keep_the_other_defaults(self):
        options = AnalysisOptions(joints={'tension_kj': {'top_internal': 0.5}})
        self.assertEqual(options.joints.tension_kj.top_internal, 0.5)
        self.assertEqual(options.joints.tension_kj.top_external, 0.42)
        self.assertEqual(options.joints.compression_kj, 0.6)

    def test_ultimate_rotation_must_exceed_yielding(self):
        with self.assertRaises(ValidationError):
            AnalysisOptions(joints={'rotations': {'external': {'yielding': 0.01, 'ultimate': 0.005}}})

    def test_every_algorithm_value_has_an_enum_member(self):
        self.assertEqual({a.value for a in analysis.SubHyerarchyAlg}, {'tot', 'avg', 'low'})
        self.assertEqual({a.value for a in analysis.SubStiffnessAlg}, {'avg', 'low'})
        self.assertEqual({a.value for a in analysis.ShearFormula}, {'NTC2018', 'NZSEE2017', 'ASCE41'})
        self.assertEqual({a.value for a in analysis.DomainMNAlg}, {'four_points', 'analytic'})

    def test_options_feed_the_strategies(self):
        settings = AnalysisSettings.from_options(AnalysisOptions(
            subassembly={'hierarchy': 'low', 'stiffness': 'low'},
            joints={'compression_kj': 0.7, 'cracking_rotation': 0.001},
        ))
        self.assertEqual(settings.hierarchy, lowest_hierarchy)
        self.assertEqual(settings.stiffness, lowest_stiffness)
        self.assertEqual(settings.joint.compression_kj, 0.7)
        self.assertEqual(settings.base_joint.cracking_rotation, 0.001)


class EnumTests(unittest.TestCase):

    def test_direction_is_a_signed_unit(self):
        self.assertEqual(Direction.Positive * 5, 5)
        self.assertEqual(Direction.Negative * 5, -5)
        self.assertEqual(-Direction.Positive, Direction.Negative)

    def test_node_types_match_config_keys(self):
        kj_keys = set(analysis.TensionKj.model_fields)
        # only the roof joints take kj from the input (NZSEE model): intermediate floors use 0.8 / anchorage
        self.assertEqual({n.value for n in NodeType if n.value.startswith('top')}, kj_keys)

    def test_element_type_values(self):
        self.assertEqual(ElementType.AboveColumn.value, 'abovecolumn')
        self.assertEqual(ElementType.LeftBeam.value, 'leftbeam')

    def test_failure_type_values(self):
        self.assertEqual([f.value for f in FailureType], [0, 1, 2])

    def test_section_type_members(self):
        self.assertEqual({s.name for s in SectionType}, {'Beam', 'Column'})

    def test_importance_class_coefficients(self):
        self.assertEqual([c.value for c in ImportanceClass], [0.7, 1., 1.5, 2])

    def test_soil_and_topographic_categories(self):
        self.assertEqual([s.value for s in SoilCategory], ['A', 'B', 'C', 'D', 'E'])
        self.assertEqual([t.value for t in TopographicCategory], ['T1', 'T2', 'T3', 'T4'])

    def test_life_times(self):
        self.assertEqual([t.value for t in LifeTime], [10, 50, 100])

    def test_risk_classes_sort_from_best_to_worst(self):
        ordered = [RiskClass.Ap, RiskClass.A, RiskClass.B, RiskClass.C, RiskClass.D, RiskClass.E, RiskClass.F, RiskClass.G]
        self.assertEqual(sorted(ordered), ordered)


if __name__ == '__main__':
    unittest.main()
