"""
Tests of the reinforced concrete section: moment-curvature, MN domain, shear, hinge length, caching.

Added before the refactor as a regression net (commit 23d2015); changes since:
- Renamed from `test_basic_section.py`: `BasicSection` became `RCSection` with injected strategies,
  built from `RCSectionData`; section data come from `to_section_data` and no config file is read.
"""
import math
import unittest
from pathlib import Path
from typing import ClassVar

import src.sections.rc_section as rc_section_module
from src.enums import Direction, SectionType
from src.io.mappers import to_section_data
from src.io.schemas import AnalysisOptions
from src.io.schemas.section_model import BasicSectionInput
from src.materials.steel import Steel
from src.sections import MNDomain, MomentCurvature, ShearEnvelope
from src.sections.models import four_points_mn_domain
from src.sections.rc_section import RCSectionData
from src.settings import AnalysisSettings
from tests.support import fixtures as fx
from tests.support import snapshots

C = fx.CONCRETE
S = fx.STEEL


def reinforcement(section, direction):
    """(As_bottom_in_tension, As_top_in_compression) for the bending direction."""
    data = section.data
    return (data.As, data.As1) if direction is Direction.Positive else (data.As1, data.As)


class MomentCurvatureEquilibriumTests(unittest.TestCase):
    """Rebuilds the strain/stress state from the returned curvature and checks equilibrium.

    Compression is positive; `axial` is the external compressive force.
    """

    SECTIONS: ClassVar[dict] = {
        'beam': {'section_type': SectionType.Beam},
        'column': {'section_type': SectionType.Column},
        'symmetric': {'section_type': SectionType.Beam, 'As': 0.0005, 'As1': 0.0005},
    }
    AXIALS = (0., 100., 300.)

    def _cases(self):
        for name, kwargs in self.SECTIONS.items():
            section = fx.make_section(**kwargs)
            for direction in (Direction.Positive, Direction.Negative):
                for axial in self.AXIALS:
                    yield f'{name}/{direction.name}/{axial}', section, direction, axial

    def test_yielding_point_satisfies_axial_equilibrium(self):
        for label, section, direction, axial in self._cases():
            with self.subTest(label):
                data = section.data
                mc = section.moment_curvature(direction, axial)
                As_bot, As_top = reinforcement(section, direction)
                d = data.h - data.cover
                x = d - S.epsilon_y / mc.phi_y                     # neutral axis from first yield of tension steel
                concrete_force = 0.5 * C.E * (mc.phi_y * x) * data.b * x
                top_steel_force = S.E * mc.phi_y * (x - data.cover) * As_top
                tension_force = S.fy * As_bot
                self.assertAlmostEqual(
                    (concrete_force + top_steel_force - tension_force) / max(axial, 1.), axial / max(axial, 1.), places=9
                )

    def test_yielding_moment_matches_stress_resultants(self):
        for label, section, direction, axial in self._cases():
            with self.subTest(label):
                data = section.data
                mc = section.moment_curvature(direction, axial)
                As_bot, As_top = reinforcement(section, direction)
                d = data.h - data.cover
                x = d - S.epsilon_y / mc.phi_y
                concrete_force = 0.5 * C.E * (mc.phi_y * x) * data.b * x
                top_steel_force = S.E * mc.phi_y * (x - data.cover) * As_top
                moment = (
                    concrete_force * (data.h / 2 - x / 3)
                    + top_steel_force * (data.h / 2 - data.cover)
                    + S.fy * As_bot * (d - data.h / 2)
                )
                self.assertAlmostEqual(mc.mom_y / moment, 1., places=9)

    def test_ultimate_point_satisfies_axial_equilibrium_with_rectangular_stress_block(self):
        for label, section, direction, axial in self._cases():
            with self.subTest(label):
                data = section.data
                mc = section.moment_curvature(direction, axial)
                As_bot, As_top = reinforcement(section, direction)
                data.h - data.cover
                x = C.epsilon_u / mc.phi_c
                concrete_force = 0.8 * C.fc * data.b * x          # stress fc over a depth of 0.8 x
                top_stress = min(S.E * mc.phi_c * (x - data.cover), S.fy)
                top_steel_force = top_stress * As_top
                residual = concrete_force + top_steel_force - S.fy * As_bot - axial
                self.assertLess(abs(residual), 1e-6 * max(1., concrete_force))

    def test_ultimate_moment_matches_stress_resultants(self):
        for label, section, direction, axial in self._cases():
            with self.subTest(label):
                data = section.data
                mc = section.moment_curvature(direction, axial)
                As_bot, As_top = reinforcement(section, direction)
                d = data.h - data.cover
                x = C.epsilon_u / mc.phi_c
                concrete_force = 0.8 * C.fc * data.b * x
                top_stress = min(S.E * mc.phi_c * (x - data.cover), S.fy)
                moment = (
                    concrete_force * (data.h / 2 - 0.4 * x)
                    + top_stress * As_top * (data.h / 2 - data.cover)
                    + S.fy * As_bot * (d - data.h / 2)
                )
                self.assertAlmostEqual(mc.mom_c / moment, 1., places=9)

    def test_ultimate_exceeds_yielding_in_moment_and_curvature(self):
        for label, section, direction, axial in self._cases():
            with self.subTest(label):
                mc = section.moment_curvature(direction, axial)
                self.assertGreater(mc.mom_c, mc.mom_y)
                self.assertGreater(mc.phi_c, mc.phi_y)
                self.assertGreater(mc.mom_y, 0.)


class MomentCurvatureSymmetryTests(unittest.TestCase):

    def test_symmetric_reinforcement_gives_identical_results_in_both_directions(self):
        section = fx.make_section(As=0.0005, As1=0.0005)
        pos = section.moment_curvature(Direction.Positive, 150.)
        neg = section.moment_curvature(Direction.Negative, 150.)
        self.assertEqual(pos, neg)

    def test_negative_bending_equals_positive_bending_of_the_flipped_section(self):
        original = fx.make_section(As=0.0006, As1=0.0004)
        flipped = fx.make_section(As=0.0004, As1=0.0006)
        for axial in (0., 200.):
            with self.subTest(axial=axial):
                a = original.moment_curvature(Direction.Negative, axial)
                b = flipped.moment_curvature(Direction.Positive, axial)
                self.assertEqual(a, b)

    def test_axial_is_rounded_to_two_decimals(self):
        section = fx.make_section()
        self.assertEqual(section.moment_curvature(Direction.Positive, 100.004),
                         section.moment_curvature(Direction.Positive, 100.))

    def test_more_tension_steel_gives_more_flexural_capacity(self):
        weak = fx.make_section(As=0.0004).moment_curvature(Direction.Positive, 0.)
        strong = fx.make_section(As=0.0008).moment_curvature(Direction.Positive, 0.)
        self.assertGreater(strong.mom_c, weak.mom_c)
        self.assertGreater(strong.mom_y, weak.mom_y)

    def test_result_is_a_moment_curvature_dataclass(self):
        self.assertIsInstance(fx.make_section().moment_curvature(Direction.Positive, 0.), MomentCurvature)


class MNDomainTests(unittest.TestCase):

    def setUp(self):
        self.section = fx.make_section(As=0.0005, As1=0.0005)     # symmetric
        self.data = self.section.data
        self.domain = four_points_mn_domain(self.data, C, S, Direction.Positive)

    def test_pure_tension_point(self):
        # A: all steel yields in tension, N = -fy (As + As1), M = 0 for a symmetric section
        self.assertAlmostEqual(self.domain.axial[0], -466000. * (0.0005 + 0.0005), places=9)
        self.assertAlmostEqual(self.domain.moment[0], 0., places=9)

    def test_pure_compression_point(self):
        # D: N = b h fc + fy (As + As1), M = 0
        expected = 0.3 * 0.5 * 25000. + 466000. * (0.0005 + 0.0005)
        self.assertAlmostEqual(self.domain.axial[3], expected, places=9)
        self.assertAlmostEqual(self.domain.moment[3], 0., places=9)

    def test_asymmetric_section_pure_tension_has_eccentricity_moment(self):
        section = fx.make_section(As=0.0006, As1=0.0004)
        domain = four_points_mn_domain(section.data, C, S, Direction.Positive)
        self.assertAlmostEqual(domain.moment[0], 466000. * (0.0006 - 0.0004) * (0.5 / 2 - 0.03), places=9)
        self.assertAlmostEqual(domain.moment[3], -domain.moment[0], places=9)

    def test_balanced_point_has_tension_steel_at_yield_strain(self):
        # C: neutral axis c = d * ecu / (ecu + ey), top steel strain by similar triangles
        ecu, ey = 0.0035, 466000. / 210000000.
        d, cover = 0.5 - 0.03, 0.03
        c = d * ecu / (ecu + ey)
        es_top = ecu * (c - cover) / c
        top = 0.0005 * min(210000000. * es_top, 466000.)
        axial = 0.8 * 0.3 * c * 25000. + top - 0.0005 * 466000.
        moment = (
            0.8 * 0.3 * c * 25000. * (0.25 - 0.4 * c)
            + top * (0.25 - cover)
            + 0.0005 * 466000. * (0.25 - cover)
        )
        self.assertAlmostEqual(self.domain.axial[2], axial, places=8)
        self.assertAlmostEqual(self.domain.moment[2], moment, places=8)

    def test_point_B_uses_a_tension_strain_of_one_percent(self):
        ecu = 0.0035
        d, cover = 0.47, 0.03
        c = d * ecu / (ecu + 0.01)
        es_top = ecu * (c - cover) / c
        top = 0.0005 * min(210000000. * es_top, 466000.)
        axial = 0.8 * 0.3 * c * 25000. + top - 0.0005 * 466000.
        self.assertAlmostEqual(self.domain.axial[1], axial, places=8)

    def test_axial_points_are_increasing_so_that_interpolation_is_valid(self):
        self.assertEqual(self.domain.axial, sorted(self.domain.axial))

    def test_moment_is_largest_near_the_balanced_point(self):
        self.assertEqual(max(self.domain.moment), self.domain.moment[2])

    def test_domain_is_a_dataclass_of_four_points(self):
        self.assertIsInstance(self.domain, MNDomain)
        self.assertEqual((len(self.domain.moment), len(self.domain.axial)), (4, 4))

    def test_negative_direction_swaps_reinforcement(self):
        section = fx.make_section(As=0.0006, As1=0.0004)
        pos = four_points_mn_domain(section.data, C, S, Direction.Positive)
        neg = four_points_mn_domain(section.data, C, S, Direction.Negative)
        self.assertAlmostEqual(pos.moment[0], -neg.moment[0], places=9)
        self.assertEqual(pos.axial[0], neg.axial[0])


class DomainInterpolationTests(unittest.TestCase):

    def setUp(self):
        self.section = fx.make_section()
        self.domain = four_points_mn_domain(self.section.data, C, S, Direction.Positive)

    def test_domain_values_are_returned_at_the_four_points(self):
        for axial, moment in zip(self.domain.axial, self.domain.moment):
            self.assertAlmostEqual(self.section.moment_capacity(axial), moment, places=9)

    def test_interpolation_is_linear_between_points(self):
        a0, a1 = self.domain.axial[1], self.domain.axial[2]
        m0, m1 = self.domain.moment[1], self.domain.moment[2]
        mid = 0.5 * (a0 + a1)
        self.assertAlmostEqual(self.section.moment_capacity(mid), 0.5 * (m0 + m1), places=9)

    def test_outside_the_domain_the_capacity_is_zero(self):
        self.assertEqual(self.section.moment_capacity(self.domain.axial[0] - 1.), 0.)
        self.assertEqual(self.section.moment_capacity(self.domain.axial[-1] + 1.), 0.)

    def test_direction_is_forwarded(self):
        section = fx.make_section(As=0.0006, As1=0.0004)
        axial = four_points_mn_domain(section.data, C, S, Direction.Positive).axial[0]
        self.assertNotAlmostEqual(
            section.moment_capacity(axial, Direction.Positive), section.moment_capacity(axial, Direction.Negative), places=3
        )


class ShearCapacityNZSEE2017Tests(unittest.TestCase):
    """
    Hand arithmetic of NZSEE 2017 Eqs. C5.24-C5.35 for a 0.30 x 0.50 section (cover 0.03, d = 0.47):
    beams Vc on 0.8 bw d with gamma 0.29 -> 0.05 (ductility 3 -> 15) and Vs = Av fy d / s; columns Vc
    on 0.8 b h with gamma 0.29 -> 0.05 (3 -> 15), Vs = Av fy D'' cot30 / s with D'' = h - 2 cover.
    alpha = 3 - Lv / h with Lv = L / 2, between 1 and 1.5.
    """

    @staticmethod
    def concrete_term(gamma, alpha, beta, area=0.3 * 0.47):
        # gamma * alpha * beta * sqrt(fc[MPa]) * 0.8 Ag * 1000, Ag = bw d for beams
        return gamma * alpha * beta * math.sqrt(25.) * 1000. * 0.8 * area

    STEEL_TERM = 5.65e-5 * 466000. * 0.47 / 0.25                                  # beams: Av fy d / s
    COLUMN_STEEL_TERM = 5.65e-5 * 466000. * 0.44 / 0.25 / math.tan(math.radians(30.))
    BETA = 0.5 + 20 * (0.0006 + 0.0004) / (0.3 * 0.5)

    def setUp(self):
        self.section = fx.make_section()

    def test_slender_element_has_alpha_one(self):
        # Lv/h = (4 / 2) / 0.5 = 4 -> 3 - 4 < 1 -> alpha = 1
        shear = self.section.shear_capacity(L=4.0, axial=0.)
        self.assertAlmostEqual(shear.cap_undamaged, 0.85 * (self.concrete_term(0.29, 1., self.BETA) + self.STEEL_TERM), places=9)
        self.assertAlmostEqual(shear.cap_residual, 0.85 * (self.concrete_term(0.05, 1., self.BETA) + self.STEEL_TERM), places=9)

    def test_squat_element_has_alpha_capped_at_one_and_a_half(self):
        # Lv/h = 0.3 / 0.5 = 0.6 -> 3 - 0.6 = 2.4 -> capped at 1.5
        shear = self.section.shear_capacity(L=0.6, axial=0.)
        self.assertAlmostEqual(shear.cap_undamaged, 0.85 * (self.concrete_term(0.29, 1.5, self.BETA) + self.STEEL_TERM), places=9)

    def test_intermediate_element_has_alpha_between_the_limits(self):
        # Lv/h = 0.9 / 0.5 = 1.8 -> alpha = 1.2
        shear = self.section.shear_capacity(L=1.8, axial=0.)
        self.assertAlmostEqual(shear.cap_undamaged, 0.85 * (self.concrete_term(0.29, 1.2, self.BETA) + self.STEEL_TERM), places=9)

    def test_beta_is_capped_at_one_for_heavy_longitudinal_reinforcement(self):
        section = fx.make_section(As=0.004, As1=0.004)
        shear = section.shear_capacity(L=4.0, axial=0.)
        self.assertAlmostEqual(shear.cap_undamaged, 0.85 * (self.concrete_term(0.29, 1., 1.) + self.STEEL_TERM), places=9)

    def test_column_uses_gross_area_and_30_degree_truss(self):
        column = fx.make_section(SectionType.Column, **fx.BEAM_DATA)    # same 0.30 x 0.50 section
        shear = column.shear_capacity(L=4.0, axial=0.)
        expected = 0.85 * (self.concrete_term(0.29, 1., self.BETA, area=0.3 * 0.5) + self.COLUMN_STEEL_TERM)
        self.assertAlmostEqual(shear.cap_undamaged, expected, places=9)

    def test_axial_force_adds_a_linear_term_to_columns(self):
        column = fx.make_section(SectionType.Column, **fx.BEAM_DATA)    # same 0.30 x 0.50 section
        base = column.shear_capacity(L=2.0, axial=0.)
        loaded = column.shear_capacity(L=2.0, axial=100.)
        # N (h - 0.15 h) / L, times the 0.85 factor
        increment = 0.85 * 100. * (0.5 - 0.15 * 0.5) / 2.0
        self.assertAlmostEqual(loaded.cap_undamaged - base.cap_undamaged, increment, places=9)
        self.assertAlmostEqual(loaded.cap_residual - base.cap_residual, increment, places=9)

    def test_tensile_axial_force_gives_no_contribution(self):
        column = fx.make_section(SectionType.Column, **fx.BEAM_DATA)    # same 0.30 x 0.50 section
        self.assertAlmostEqual(column.shear_capacity(L=2.0, axial=-100.).cap_undamaged,
                               column.shear_capacity(L=2.0, axial=0.).cap_undamaged, places=9)

    def test_steel_term_is_shared_between_undamaged_and_residual(self):
        shear = self.section.shear_capacity(L=4.0, axial=0.)
        difference = shear.cap_undamaged - shear.cap_residual
        self.assertAlmostEqual(difference, 0.85 * (0.29 - 0.05) * self.BETA * 5000. * 0.8 * 0.3 * 0.47, places=9)

    def test_ductility_limits_of_beams_and_columns(self):
        beam = self.section.shear_capacity(L=2.0)
        column = fx.make_section(SectionType.Column, **fx.BEAM_DATA).shear_capacity(L=2.0)
        self.assertEqual((beam.duc_undamaged, beam.duc_residual), (3, 15))
        self.assertEqual((column.duc_undamaged, column.duc_residual), (3, 15))

    def test_length_and_axial_are_rounded_to_two_decimals(self):
        self.assertEqual(self.section.shear_capacity(2.004, 10.004), self.section.shear_capacity(2.0, 10.0))

    def test_more_stirrups_increase_capacity(self):
        dense = fx.make_section(s=0.1).shear_capacity(2.0)
        sparse = fx.make_section(s=0.4).shear_capacity(2.0)
        self.assertGreater(dense.cap_undamaged, sparse.cap_undamaged)

    def test_result_is_a_shear_envelope(self):
        self.assertIsInstance(self.section.shear_capacity(2.0), ShearEnvelope)

    def test_ntc2018_formulation_resolves_to_the_circolare_model(self):
        from src.sections.models.ntc2018_shear import ntc2018_shear
        options = AnalysisOptions(sections={'shear': 'NTC2018'})
        self.assertIs(AnalysisSettings.from_options(options).shear, ntc2018_shear)


class PlasticHingeLengthTests(unittest.TestCase):

    def test_hinge_length_without_cap_on_the_ratio(self):
        # k = 0.2 (fu/fy - 1) = 0.0789...; lp = k L / 2 + 0.022 fy db
        section = fx.make_section(eq_bar_diameter=0.016)
        k = 0.2 * (650000. / 466000. - 1.)
        expected = k * 2.0 / 2. + 0.022 * 466000. * 0.016 * 1e-3
        self.assertAlmostEqual(section.plastic_hinge_length(2.0), expected, places=12)

    def test_k_is_capped_at_008(self):
        hard_steel = Steel(name='hard', fy=400000., fu=1000000., E=210000000., epsilon_u=0.1)
        section = fx.make_section(steel=hard_steel, eq_bar_diameter=0.016)
        expected = 0.08 * 3.0 / 2. + 0.022 * 400000. * 0.016 * 1e-3
        self.assertAlmostEqual(section.plastic_hinge_length(3.0), expected, places=12)

    def test_hinge_length_grows_linearly_with_shear_length(self):
        section = fx.make_section()
        a, b, c = (section.plastic_hinge_length(L) for L in (1., 2., 3.))
        self.assertAlmostEqual(b - a, c - b, places=12)

    def test_strain_penetration_is_the_intercept(self):
        section = fx.make_section(eq_bar_diameter=0.02)
        self.assertAlmostEqual(section.plastic_hinge_length(0.), 0.022 * 466000. * 0.02 * 1e-3, places=12)


class SectionAccessorTests(unittest.TestCase):

    def setUp(self):
        self.section = fx.make_section()

    def test_geometry_accessors(self):
        self.assertEqual(self.section.height, 0.5)
        self.assertEqual(self.section.width, 0.3)
        self.assertAlmostEqual(self.section.depth, 0.47, places=12)

    def test_material_accessors(self):
        self.assertIs(self.section.concrete, C)
        self.assertIs(self.section.steel, S)

    def test_section_type_accessor(self):
        self.assertIs(self.section.section_type, SectionType.Beam)
        self.assertIs(fx.make_section(SectionType.Column).section_type, SectionType.Column)

    def test_section_data_accessor(self):
        self.assertEqual(self.section.data.name, 'beam')

    def test_string_representation(self):
        text = str(self.section)
        for expected in ('section id      : beam', 'h               : 0.5', 'concrete        : C25', 'steel           : FeB38k'):
            self.assertIn(expected, text)

    def test_section_data_is_built_from_validated_input(self):
        validated = BasicSectionInput(**fx.BEAM_DATA)
        data = to_section_data(validated)
        self.assertEqual(data, RCSectionData(**fx.BEAM_DATA))

    def test_section_data_is_hashable_and_immutable(self):
        data = RCSectionData(**fx.BEAM_DATA)
        self.assertEqual(hash(data), hash(RCSectionData(**fx.BEAM_DATA)))


class SectionGoldenTests(unittest.TestCase):
    """Frozen numbers of the current implementation; see tests/support/generate_golden.py."""

    def test_section_results_match_golden(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            actual = snapshots.section_snapshot()
        fx.assert_close(self, actual, fx.load_golden('sections'), rtol=fx.RTOL_CLOSED_FORM)


if __name__ == '__main__':
    unittest.main()


class SectionCacheTests(unittest.TestCase):

    def test_repeated_moment_curvature_hits_the_module_cache(self):
        section = fx.make_section(h=0.61, name='cache-probe')
        section.moment_curvature(Direction.Positive, 123.456)
        before = rc_section_module._moment_curvature.cache_info()
        section.moment_curvature(Direction.Positive, 123.4561)
        after = rc_section_module._moment_curvature.cache_info()
        self.assertEqual(after.hits, before.hits + 1)
        self.assertEqual(after.misses, before.misses)

    def test_equal_sections_share_cache_entries(self):
        first = fx.make_section(h=0.62, name='cache-probe-2')
        second = fx.make_section(h=0.62, name='cache-probe-2')
        first.mn_domain(Direction.Positive)
        before = rc_section_module._mn_domain.cache_info()
        self.assertIs(second.mn_domain(Direction.Positive), first.mn_domain(Direction.Positive))
        self.assertEqual(rc_section_module._mn_domain.cache_info().misses, before.misses)

    def test_sections_do_not_load_configuration(self):
        root = Path(rc_section_module.__file__).parent
        for path in root.rglob('*.py'):
            text = path.read_text()
            self.assertNotIn('src.io', text, path)
