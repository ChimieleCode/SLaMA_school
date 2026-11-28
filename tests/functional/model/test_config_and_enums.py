import unittest

from pydantic import ValidationError

from model import config
from model.enums import (
    Direction,
    ElementType,
    FailureType,
    ImportanceClass,
    LifeTime,
    NodeType,
    RiskClass,
    SectionType,
    SoilCategory,
    TopographicCategory,
)
from src.utils import import_configuration


class ConfigFileTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.cfg = import_configuration(config.CONFIG_PATH, object_hook=config.MNINTConfig)

    def test_config_path_is_relative_to_repo_root(self):
        self.assertEqual(str(config.CONFIG_PATH), 'src/conf/config.yaml')
        self.assertTrue(config.CONFIG_PATH.exists())

    def test_default_algorithm_choices(self):
        self.assertIs(self.cfg.element_settings.moment_curvature, config.MomentCurvatureAlg.StressBlock)
        self.assertIs(self.cfg.element_settings.shear_formulation, config.ShearFormula.NZSEE2017)
        self.assertIs(self.cfg.element_settings.domain_mn, config.DomainMNAlg.FourPoints)
        self.assertIs(self.cfg.subassembly_settings.sub_hierarchy, config.SubHyerarchyAlg.Average)
        self.assertIs(self.cfg.subassembly_settings.sub_stiffness, config.SubStiffnessAlg.Average)

    def test_joint_tension_factors(self):
        kj = self.cfg.nodes.tension_kj_values
        self.assertEqual((kj.internal, kj.external, kj.top_internal, kj.top_external), (0.8, 0.42, 0.42, 0.42))
        self.assertIsNone(kj.base)

    def test_node_rotation_limits(self):
        self.assertEqual(self.cfg.nodes.external_node_rotation.yielding, 0.005)
        self.assertEqual(self.cfg.nodes.external_node_rotation.ultimate, 0.01)
        self.assertEqual(self.cfg.nodes.internal_node_rotation.yielding, 0.0075)
        self.assertEqual(self.cfg.nodes.internal_node_rotation.ultimate, 0.015)

    def test_node_rotation_field_order_matters_to_get_node_rotations(self):
        # subassembly.get_node_rotations unpacks __dict__.values() as (yielding, ultimate)
        self.assertEqual(list(self.cfg.nodes.internal_node_rotation.__dict__), ['yielding', 'ultimate'])

    def test_compression_and_cracking_constants(self):
        self.assertEqual(self.cfg.nodes.compression_kj_value, 0.6)
        self.assertEqual(self.cfg.nodes.cracking_rotation, 0.0002)

    def test_unknown_algorithm_is_rejected(self):
        with self.assertRaises(ValidationError):
            config.ElementConfig(moment_curvature='nope', shear_formulation='NZSEE2017', domain_mn='four_points')

    def test_every_configured_algorithm_value_has_an_enum_member(self):
        self.assertEqual({a.value for a in config.SubHyerarchyAlg}, {'tot', 'avg', 'low'})
        self.assertEqual({a.value for a in config.SubStiffnessAlg}, {'avg', 'low'})
        self.assertEqual({a.value for a in config.ShearFormula}, {'NTC2018', 'NZSEE2017'})


class EnumTests(unittest.TestCase):

    def test_direction_is_a_signed_unit(self):
        self.assertEqual(Direction.Positive * 5, 5)
        self.assertEqual(Direction.Negative * 5, -5)
        self.assertEqual(-Direction.Positive, Direction.Negative)

    def test_node_types_match_config_keys(self):
        kj_keys = set(config.NodeTensionValues.model_fields)
        self.assertEqual({n.value for n in NodeType}, kj_keys)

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
