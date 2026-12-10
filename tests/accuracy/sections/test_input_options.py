"""
Tests of the user options: every formula is checked by hand arithmetic against the source cited in
the module that implements it, and the defaults reproduce the original strategies.
"""
import math
import unittest

from src.elements.models import shear_interaction_moment_rotation
from src.elements.models.code_moment_rotation import CodeMomentRotation, nzsee_bar_buckling_rotation
from src.elements.protocols import End
from src.enums import Direction, NodeType, SectionType
from src.io.schemas import AnalysisOptions
from src.joints.code_joints import KJ_EXTERIOR, RigidJoint
from src.sections.models import four_points_mn_domain, stress_block_moment_curvature
from src.sections.models.confinement import EPS_CU_CONFINED_MAX, confined_core, confinement_effective
from src.sections.models.moment_curvature import AnalyticMNDomain, RCMomentCurvature
from src.sections.models.ntc2018_shear import ntc2018_shear
from src.sections.models.plastic_hinge import ReducedPlasticHinge, ntc2018_plastic_hinge, priestley_plastic_hinge
from src.sections.rc_section import RCSectionData
from src.settings import AnalysisSettings
from tests.support import fixtures as fx

C, S = fx.CONCRETE, fx.STEEL
COLUMN = RCSectionData(**{**fx.COLUMN_DATA, 's': 0.08})


class DefaultsTests(unittest.TestCase):

    def test_default_options_select_the_default_strategies(self):
        settings = AnalysisSettings.from_options(AnalysisOptions())
        self.assertIs(settings.moment_curvature, stress_block_moment_curvature)
        self.assertEqual(settings.mn_domain, AnalyticMNDomain('unconfined'))      # analytic M-N domain is the default
        self.assertIs(AnalysisSettings.from_options(AnalysisOptions(sections={'mn_domain': 'four_points'})).mn_domain,
                      four_points_mn_domain)
        self.assertIs(settings.plastic_hinge, priestley_plastic_hinge)
        self.assertIs(settings.moment_rotation, shear_interaction_moment_rotation)
        self.assertEqual(settings.beam_negative_moment_factor, 1.0)

    def test_default_moment_curvature_object_equals_the_function(self):
        for axial in (0., 300., 900.):
            self.assertEqual(RCMomentCurvature()(COLUMN, C, S, Direction.Positive, axial),
                             stress_block_moment_curvature(COLUMN, C, S, Direction.Positive, axial))

    def test_options_select_the_new_strategies(self):
        settings = AnalysisSettings.from_options(AnalysisOptions(
            sections={'confinement': 'auto', 'mn_domain': 'analytic', 'plastic_hinge': 'ntc2018',
                      'hinge_reduction': True, 'yield_rotation': 'ntc2018', 'beam_flange': {'enabled': True}},
            joints={'model': 'rigid'}))
        self.assertEqual(settings.column_moment_curvature, RCMomentCurvature('auto', 'first_yield'))
        self.assertEqual(settings.moment_curvature, RCMomentCurvature('unconfined', 'first_yield'))
        self.assertEqual(settings.column_mn_domain, AnalyticMNDomain('auto'))
        self.assertEqual(settings.plastic_hinge, ReducedPlasticHinge(ntc2018_plastic_hinge))
        self.assertEqual(settings.moment_rotation, CodeMomentRotation('ntc2018', 'none'))
        self.assertIsInstance(settings.joint, RigidJoint)
        self.assertEqual(settings.beam_negative_moment_factor, 1.3)


class ConfinementTests(unittest.TestCase):

    def test_nzsee_detailing_rules(self):
        # d = 0.37 m, db = 0.014 m: s < d/2 and s < 12 db = 0.168 m -> confined
        self.assertTrue(confinement_effective(COLUMN)[0])
        self.assertFalse(confinement_effective(RCSectionData(**{**fx.COLUMN_DATA, 's': 0.20}))[0])   # s >= d/2
        self.assertFalse(confinement_effective(RCSectionData(**{**fx.COLUMN_DATA, 's': 0.17}))[0])   # s >= 12 db
        hooked = RCSectionData(**{**fx.COLUMN_DATA, 's': 0.08, 'stirrup_hook_angle': 90.})
        self.assertFalse(confinement_effective(hooked)[0])

    def test_mander_core_by_hand(self):
        core = confined_core(COLUMN, C, S)
        offset = 0.03 - 0.007
        self.assertAlmostEqual(core.b_c, 0.3 - 2 * offset, places=12)
        self.assertAlmostEqual(core.h_c, 0.4 - 2 * offset, places=12)
        rho = 5.65e-5 / (0.08 * core.h_c) + 5.65e-5 / (0.08 * core.b_c)
        rho_cc = 0.0006 / (core.b_c * core.h_c)
        wx, wy = core.b_c - 0.014, core.h_c - 0.014
        ke = ((1 - (2 * wx ** 2 + 2 * wy ** 2) / (6 * core.b_c * core.h_c))
              * (1 - (0.08 - 0.014) / (2 * core.b_c)) * (1 - (0.08 - 0.014) / (2 * core.h_c)) / (1 - rho_cc))
        r = 0.5 * ke * rho * 466000. / 25000.
        self.assertAlmostEqual(core.fcc, 25000. * (-1.254 + 2.254 * math.sqrt(1 + 7.94 * r) - 2 * r), places=6)
        self.assertAlmostEqual(core.eps_cc, 0.002 * (1 + 5 * (core.fcc / 25000. - 1)), places=12)
        self.assertLessEqual(core.eps_cu, EPS_CU_CONFINED_MAX)

    def test_confinement_increases_the_curvature_capacity(self):
        steel = fx.Steel(name='B450', fy=450000., fu=540000., E=2e8, epsilon_u=0.06)
        data = RCSectionData(h=0.5, b=0.5, As=1.5e-3, As1=1.5e-3, cover=0.04, eq_bar_diameter=0.02,
                             Ast=2.26e-4, s=0.06, name='c')
        unconfined = RCMomentCurvature()(data, C, steel, Direction.Positive, 1000.)
        confined = RCMomentCurvature('confined')(data, C, steel, Direction.Positive, 1000.)
        self.assertGreater(confined.phi_c, 2 * unconfined.phi_c)
        self.assertGreaterEqual(confined.mom_c, unconfined.mom_c)


class YieldTests(unittest.TestCase):

    def test_nzsee_yield_curvature_is_2_ey_over_h_at_the_probable_moment(self):
        mc = RCMomentCurvature('unconfined', 'nzsee')(COLUMN, C, S, Direction.Positive, 300.)
        self.assertAlmostEqual(mc.phi_y, 2.0 * S.epsilon_y / 0.4, places=12)
        self.assertEqual(mc.mom_y, mc.mom_c)

    def test_ntc2018_yield_rotation_by_hand(self):
        section = fx.make_section(SectionType.Column, s=0.08)
        phi_y, L = 0.008, 3.0
        expected = phi_y * 1.5 / 3 + 0.0013 * (1 + 1.5 * 0.4 / 1.5) + 0.13 * phi_y * 0.014 * 466. / math.sqrt(25.)
        self.assertAlmostEqual(CodeMomentRotation('ntc2018').yielding_rotation(section, L, phi_y), expected, places=12)
        self.assertAlmostEqual(CodeMomentRotation('nzsee').yielding_rotation(section, L, phi_y), phi_y * 1.5 / 3, places=12)


class PlasticHingeTests(unittest.TestCase):

    def test_ntc2018_hinge_by_hand(self):
        lv = 1.5
        lpl = 0.1 * lv + 0.17 * 0.4 + 0.24 * 0.014 * 466. / math.sqrt(25.)
        self.assertAlmostEqual(ntc2018_plastic_hinge(COLUMN, S, 3.0, C), lpl * (1 - 0.5 * lpl / lv), places=12)

    def test_nzsee_reduction_is_one_fifth(self):
        self.assertAlmostEqual(ReducedPlasticHinge(priestley_plastic_hinge)(COLUMN, S, 3.0, C),
                               0.2 * priestley_plastic_hinge(COLUMN, S, 3.0), places=12)


class BarBucklingTests(unittest.TestCase):

    def test_nzsee_eq_c5_11_by_hand(self):
        section = fx.make_section(SectionType.Column, s=0.08)
        offset = 0.03 - 0.007
        rho_s = 5.65e-5 / (0.08 * (0.4 - 2 * offset)) + 5.65e-5 / (0.08 * (0.3 - 2 * offset))
        rho_eff = rho_s * 466000. / 25000.
        nu = 300. / (0.3 * 0.4 * 25000.)
        # s = 0.08 m <= 6 db = 0.084 m -> ke_bb = 40
        expected = 0.0325 * (1 + 40 * rho_eff * 0.014 / 0.4) * (1 - nu) * (1 + 1.5 / (10 * 0.4))
        self.assertAlmostEqual(nzsee_bar_buckling_rotation(section, 3.0, 300.), expected, places=12)

    def test_ke_bb_is_zero_beyond_6_db(self):
        section = fx.make_section(SectionType.Column, s=0.25)
        self.assertAlmostEqual(nzsee_bar_buckling_rotation(section, 3.0, 0.), 0.0325 * (1 + 1.5 / 4.), places=12)


class NTC2018ShearTests(unittest.TestCase):

    def test_cyclic_resistance_by_hand(self):
        L, N = 3.0, 300.
        d, ac, lv = 0.37, 0.3 * 0.37, 1.5
        x = 0.4 * (0.25 + 0.85 * N / (ac * 25000.))
        rho = 0.0006 / ac
        vw = 5.65e-5 / 0.08 * 0.9 * d * 466000.
        vc = 0.16 * max(0.5, 100 * rho) * (1 - 0.16 * min(5., lv / 0.4)) * 5. * 1e3 * ac

        def vr(mu_pl):
            return (0.4 - x) / (2 * lv) * N + (1 - 0.05 * mu_pl) * (vc + vw)

        env = ntc2018_shear(COLUMN, C, S, L, N, SectionType.Column)
        self.assertEqual(env.ductility, 'rotation')
        self.assertEqual((env.duc_undamaged, env.duc_residual), (2.0, 6.0))
        self.assertAlmostEqual(env.points[0][1], vr(2.0), places=6)
        self.assertAlmostEqual(env.cap_residual, vr(5.0), places=6)
        self.assertGreaterEqual(env.cap_undamaged, vr(1.0) - 1e-9)


class ASCE41ShearTests(unittest.TestCase):

    def test_column_eq_10_3_by_hand(self):
        from src.sections.models.asce41_shear import asce41_shear
        L, N = 3.0, 300.
        d, ag = 0.32, 0.12
        m_vd = min(max(1.5 / d, 2.), 4.)
        vc = 0.5 * 5000. / m_vd * math.sqrt(1 + N / (0.5 * 5000. * ag)) * 0.8 * ag
        vs = 5.65e-5 * 466000. * d / 0.08          # s = 0.08 <= d/2: fully effective
        env = asce41_shear(COLUMN, C, S, L, N, SectionType.Column)
        self.assertAlmostEqual(env.cap_undamaged, vc + vs, places=6)
        self.assertAlmostEqual(env.cap_residual, 0.7 * (vc + vs), places=6)
        self.assertEqual((env.duc_undamaged, env.duc_residual, env.ductility), (2.0, 6.0, 'rotation'))

    def test_beam_loses_vc_at_moderate_ductility(self):
        from src.sections.models.asce41_shear import asce41_shear
        data = RCSectionData(**fx.BEAM_DATA)      # s = 0.25 > d/2 = 0.235: stirrups 50% effective
        env = asce41_shear(data, C, S, 4.0, 0., SectionType.Beam)
        vs = 0.5 * 5.65e-5 * 466000. * 0.47 / 0.25
        self.assertAlmostEqual(env.cap_residual, vs, places=6)
        self.assertAlmostEqual(env.cap_undamaged, 0.17 * 5000. * 0.3 * 0.47 + vs, places=6)


class JointTests(unittest.TestCase):

    def test_nzsee_exterior_coefficients(self):
        self.assertEqual(KJ_EXTERIOR, {'bent_in': 0.4, 'bent_away': 0.3, 'plain_hooked': 0.2})

    def test_nzsee_joint_uses_the_anchorage_and_checks_compression_of_top_interior_joints(self):
        settings = AnalysisSettings.from_options(AnalysisOptions(joints={'model': 'nzsee', 'exterior_anchorage': 'bent_away'}))
        self.assertEqual(settings.joint.tension_kj(NodeType.External), 0.3)
        self.assertEqual(settings.joint.tension_kj(NodeType.TopExternal), 0.42)
        self.assertEqual(settings.joint.tension_kj(NodeType.TopInternal), 0.42)
        self.assertEqual(settings.joint.tension_kj(NodeType.Internal), 0.8)

    def test_default_joint_is_nzsee_with_plain_hooked_bars(self):
        joint = AnalysisSettings.from_options(AnalysisOptions()).joint
        self.assertEqual(type(joint).__name__, 'NZSEEJoint')
        self.assertEqual(joint.tension_kj(NodeType.External), 0.2)
        self.assertEqual(joint.tension_kj(NodeType.Internal), 0.8)

    def test_principal_stress_model_is_no_longer_an_option(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            AnalysisOptions(joints={'model': 'principal_stress'})


class UnequalBeamDepthTests(unittest.TestCase):

    def test_option_reaches_every_joint_model(self):
        for model in ('rigid', 'nzsee'):
            settings = AnalysisSettings.from_options(AnalysisOptions(joints={'model': model, 'unequal_beam_depths': True}))
            self.assertTrue(settings.joint.allow_unequal_beams)
        self.assertFalse(AnalysisSettings.from_options(AnalysisOptions()).joint.allow_unequal_beams)


class JointBackboneTests(unittest.TestCase):

    def test_option_reaches_every_joint_model(self):
        for model in ('rigid', 'nzsee'):
            settings = AnalysisSettings.from_options(AnalysisOptions(joints={'model': model, 'backbone': 'bilinear'}))
            self.assertTrue(settings.joint.bilinear_backbone)
        self.assertFalse(AnalysisSettings.from_options(AnalysisOptions()).joint.bilinear_backbone)

    def test_subassembly_stiffness_uses_the_joint_yield_rotation(self):
        from types import SimpleNamespace
        from src.subassembly.stiffness import joint_stiffness_rotation
        for bilinear, expected in ((False, 0.0002), (True, 0.005)):
            joint = RigidJoint(internal_rotations=(0.0075, 0.015), external_rotations=(0.005, 0.01),
                               cracking_rotation=0.0002, bilinear_backbone=bilinear)
            sub = SimpleNamespace(joint=joint, node_type=NodeType.External)
            self.assertEqual(joint_stiffness_rotation(sub), expected)


class JointRotationReferenceTests(unittest.TestCase):
    """Pampanin, Magenes & Carr (2003), Eq. 2: subassembly drift = joint + column + beam contributions"""

    def sub(self, panel: bool):
        from types import SimpleNamespace
        mr = lambda m, r: SimpleNamespace(mom_y=m, rot_y=r)            # noqa: E731
        member = lambda m, r: SimpleNamespace(moment_rotation=lambda *a, **k: mr(m, r))   # noqa: E731
        joint = RigidJoint(internal_rotations=(0.0075, 0.015), external_rotations=(0.005, 0.01),
                           cracking_rotation=0.0002, panel_rotations=panel)
        # exterior node with a column above: one beam (100 kNm at 0.01 rad), two columns (80 kNm at 0.008 rad)
        return SimpleNamespace(joint=joint, node_type=NodeType.External, axial=100.,
                               left_beam=None, right_beam=member(100., 0.01),
                               below_column=member(80., 0.008), above_column=member(80., 0.008),
                               joint_moment_capacity=lambda axial: 30.)

    def test_elastic_rotation_by_hand(self):
        from src.subassembly.joint_drift import members_elastic_rotation
        # M_node = 2 x 30 = 60 kNm; K_beams = 10000, K_columns = 2 x 10000 kNm/rad
        self.assertAlmostEqual(members_elastic_rotation(self.sub(True)), 60. / 10000. + 60. / 20000.)

    def test_panel_rotations_add_the_elastic_part_only_when_selected(self):
        from src.subassembly.joint_drift import joint_subassembly_rotations
        self.assertEqual(joint_subassembly_rotations(self.sub(False)), (0.005, 0.01))
        rot_y, rot_c = joint_subassembly_rotations(self.sub(True))
        self.assertAlmostEqual(rot_y, 0.005 + 0.009)
        self.assertAlmostEqual(rot_c, 0.01 + 0.009)

    def test_option_reaches_every_joint_model(self):
        for model in ('rigid', 'nzsee'):
            settings = AnalysisSettings.from_options(AnalysisOptions(joints={'model': model, 'rotation_reference': 'panel'}))
            self.assertTrue(settings.joint.panel_rotations)
        self.assertFalse(AnalysisSettings.from_options(AnalysisOptions()).joint.panel_rotations)


class MaterialsPerSectionTests(unittest.TestCase):

    def test_sections_pick_their_materials_by_name(self):
        from src.io.mappers import build_frame_sections, to_materials
        from src.io.schemas import BasicSectionCollectionInput, SimpleMaterialInput
        mats = SimpleMaterialInput(concrete={'name': 'C25', 'fc': 25000., 'E': 3e7, 'epsilon_0': 0.002, 'epsilon_u': 0.0035},
                                   steel=[{'name': 'S300', 'fy': 300000., 'fu': 390000., 'E': 2e8, 'epsilon_u': 0.06},
                                          {'name': 'S450', 'fy': 450000., 'fu': 540000., 'E': 2e8, 'epsilon_u': 0.06}])
        secs = BasicSectionCollectionInput(columns=[{**fx.COLUMN_DATA, 'steel_id': 'S450'}], beams=[fx.BEAM_DATA])
        concretes, steels = to_materials(mats)
        built = build_frame_sections(secs, concretes, steels, AnalysisSettings.from_options(AnalysisOptions()))
        self.assertEqual(built.columns[0].steel.name, 'S450')
        self.assertEqual(built.beams[0].steel.name, 'S300')      # no id: first of the list


class FlangeTests(unittest.TestCase):

    def test_negative_moments_of_beams_are_amplified(self):
        settings = AnalysisSettings.from_options(AnalysisOptions(sections={'beam_flange': {'enabled': True, 'factor': 1.5}}))
        plain = fx.make_section()
        flanged = fx.make_section(settings=settings)
        object.__setattr__(flanged, 'negative_moment_factor', settings.beam_negative_moment_factor)
        a = plain.moment_curvature(Direction.Negative)
        b = flanged.moment_curvature(Direction.Negative)
        self.assertAlmostEqual(b.mom_c, 1.5 * a.mom_c, places=9)
        self.assertEqual(flanged.moment_curvature(Direction.Positive), plain.moment_curvature(Direction.Positive))


class AnalyticDomainTests(unittest.TestCase):

    def test_domain_matches_the_capacity_point_of_the_moment_curvature(self):
        import numpy as np
        domain = AnalyticMNDomain()(COLUMN, C, S, Direction.Positive)
        for axial in domain.axial[5:30:5]:
            m = float(np.interp(axial, domain.axial, domain.moment))
            self.assertAlmostEqual(m, stress_block_moment_curvature(COLUMN, C, S, Direction.Positive, axial).mom_c, places=6)


if __name__ == '__main__':
    unittest.main()
