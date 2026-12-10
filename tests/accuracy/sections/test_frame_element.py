"""
Tests of the moment-rotation of a frame element: no-shear branch, shear branches, identity, golden grid.

Added before the refactor as a regression net (commit 23d2015); changes since:
- Renamed from `test_basic_element.py`: `BasicElement` became `FrameElement` with an injected
  moment-rotation strategy; calls use `End` and `shear_interaction`.
"""
import unittest
import warnings

from src.elements import End, MomentRotation
from src.elements.frame_element import FrameElement, _moment_rotation
from src.enums import Direction, FailureType, SectionType
from tests.support import fixtures as fx
from tests.support import snapshots


def nominal(element, direction=Direction.Positive, axial=0.):
    """Reference curve points computed from the section, independently of FrameElement."""
    section = element.section_at(End.I)
    length = element.length
    mc = section.moment_curvature(direction, axial)
    hinge = section.plastic_hinge_length(length)
    rot_y = mc.phi_y * length / 6.
    rot_c = rot_y + hinge * (mc.phi_c - mc.phi_y)
    shear = section.shear_capacity(length, axial)
    return {
        'mc': mc, 'hinge': hinge, 'rot_y': rot_y, 'rot_c': rot_c, 'shear': shear,
        'shear_mom_u': shear.cap_undamaged * length / 2., 'shear_mom_r': shear.cap_residual * length / 2.,
        'shear_rot_u': rot_y + (shear.duc_undamaged - 1) * hinge * mc.phi_y,
        'shear_rot_r': rot_y + (shear.duc_residual - 1) * hinge * mc.phi_y,
    }


# Parameter sets (length, Ast, stirrup spacing, axial) that land on each branch of moment_rotation,
# for a column element (NZSEE 2017 shear: the axial load contributes to the shear of columns only).
FRAGILE = {'L': 0.6, 'Ast': 2e-6, 's': 0.1, 'axial': 0.}               # elastic shear failure
RESIDUAL_ABOVE = {'L': 0.6, 'Ast': 1e-4, 's': 0.1, 'axial': 0.}         # residual shear >= moment capacity
SLOPE_NO_CROSS = {'L': 0.6, 'Ast': 5e-5, 's': 0.1, 'axial': 600.}       # shear envelope never meets the curve
INTERSECTION = {'L': 0.6, 'Ast': 5e-5, 's': 0.1, 'axial': 200.}         # crosses inside the envelope
INTERSECTION_EXTENDED = {'L': 0.6, 'Ast': 5e-5, 's': 0.1, 'axial': 0.}  # envelope extended past residual rotation


def element_for(params):
    return fx.make_element(params['L'], SectionType.Column, Ast=params['Ast'], s=params['s'])


def reference_for(params):
    return nominal(element_for(params), Direction.Positive, params['axial'])


class NoShearInteractionTests(unittest.TestCase):

    def test_yielding_rotation_is_phi_y_times_L_over_6(self):
        element = fx.make_element(2.0)
        ref = nominal(element)
        result = element.moment_rotation(End.I, Direction.Positive, 0., False)
        self.assertAlmostEqual(result.rot_y, ref['mc'].phi_y * 2.0 / 6., places=12)

    def test_capping_rotation_adds_plastic_hinge_rotation(self):
        element = fx.make_element(2.0)
        ref = nominal(element)
        result = element.moment_rotation(End.I, Direction.Positive, 0., False)
        self.assertAlmostEqual(result.rot_c, ref['rot_c'], places=12)

    def test_moments_come_from_the_section(self):
        element = fx.make_element(2.0)
        ref = nominal(element)
        result = element.moment_rotation(End.I, Direction.Positive, 0., False)
        self.assertEqual((result.mom_y, result.mom_c), (ref['mc'].mom_y, ref['mc'].mom_c))

    def test_failure_is_moment(self):
        self.assertIs(fx.make_element(2.0).moment_rotation(End.I, Direction.Positive, 0., False).failure, FailureType.Moment)

    def test_longer_element_has_larger_rotations_but_equal_moments(self):
        short = fx.make_element(1.0).moment_rotation(End.I, Direction.Positive, 0., False)
        long = fx.make_element(3.0).moment_rotation(End.I, Direction.Positive, 0., False)
        self.assertGreater(long.rot_y, short.rot_y)
        self.assertGreater(long.rot_c, short.rot_c)
        self.assertEqual((long.mom_y, long.mom_c), (short.mom_y, short.mom_c))

    def test_yielding_rotation_is_proportional_to_length(self):
        a = fx.make_element(1.0).moment_rotation(End.I, Direction.Positive, 0., False)
        b = fx.make_element(3.0).moment_rotation(End.I, Direction.Positive, 0., False)
        self.assertAlmostEqual(b.rot_y / a.rot_y, 3., places=12)

    def test_direction_changes_the_result_of_an_asymmetric_section(self):
        element = fx.make_element(2.0)
        pos = element.moment_rotation(End.I, Direction.Positive, 0., False)
        neg = element.moment_rotation(End.I, Direction.Negative, 0., False)
        self.assertNotAlmostEqual(pos.mom_c, neg.mom_c, places=3)


class ShearBranchTests(unittest.TestCase):

    def assertNominalMoment(self, result, ref):
        self.assertIs(result.failure, FailureType.Moment)
        self.assertEqual((result.mom_y, result.mom_c), (ref['mc'].mom_y, ref['mc'].mom_c))
        self.assertAlmostEqual(result.rot_y, ref['rot_y'], places=12)
        self.assertAlmostEqual(result.rot_c, ref['rot_c'], places=12)

    def test_elastic_shear_failure_is_fragile(self):
        element = element_for(FRAGILE)
        ref = reference_for(FRAGILE)
        result = element.moment_rotation(End.I, Direction.Positive, FRAGILE['axial'], True)
        self.assertIs(result.failure, FailureType.ShearFragile)
        self.assertLessEqual(ref['shear_mom_u'], ref['mc'].mom_y)
        # the element fails at the shear capacity, on the elastic branch of the moment-rotation curve
        self.assertAlmostEqual(result.mom_y, ref['shear_mom_u'], places=9)
        self.assertAlmostEqual(result.mom_c, ref['shear_mom_u'], places=9)
        failure_rotation = ref['shear_mom_u'] * ref['rot_y'] / ref['mc'].mom_y
        self.assertAlmostEqual(result.rot_y, failure_rotation, places=12)
        self.assertAlmostEqual(result.rot_c, failure_rotation, places=12)

    def test_fragile_failure_happens_before_yielding(self):
        element = element_for(FRAGILE)
        ref = reference_for(FRAGILE)
        result = element.moment_rotation(End.I, Direction.Positive, FRAGILE['axial'], True)
        self.assertLess(result.rot_c, ref['rot_y'])

    def test_high_residual_shear_capacity_means_no_interaction(self):
        element = element_for(RESIDUAL_ABOVE)
        ref = reference_for(RESIDUAL_ABOVE)
        self.assertGreaterEqual(ref['shear_mom_r'], ref['mc'].mom_c)
        self.assertNominalMoment(element.moment_rotation(End.I, Direction.Positive, RESIDUAL_ABOVE['axial'], True), ref)

    def test_envelope_that_never_meets_the_curve_means_no_interaction(self):
        element = element_for(SLOPE_NO_CROSS)
        ref = reference_for(SLOPE_NO_CROSS)
        shear_slope = (ref['shear_mom_r'] - ref['shear_mom_u']) / (ref['shear_rot_r'] - ref['shear_rot_u'])
        moment_slope = (ref['mc'].mom_c - ref['shear_mom_u']) / (ref['rot_c'] - ref['shear_rot_u'])
        self.assertGreaterEqual(shear_slope, moment_slope)
        self.assertNominalMoment(element.moment_rotation(End.I, Direction.Positive, SLOPE_NO_CROSS['axial'], True), ref)

    def _assert_ductile_shear(self, params, extended):
        element = element_for(params)
        ref = reference_for(params)
        result = element.moment_rotation(End.I, Direction.Positive, params['axial'], True)
        self.assertIs(result.failure, FailureType.ShearDuctile)
        self.assertEqual(ref['shear_rot_r'] <= ref['rot_c'], extended)

        # yielding point is untouched by shear
        self.assertEqual(result.mom_y, ref['mc'].mom_y)
        self.assertAlmostEqual(result.rot_y, ref['rot_y'], places=12)

        # capping point is reduced to the intersection
        self.assertLess(result.mom_c, ref['mc'].mom_c)
        self.assertLess(result.rot_c, ref['rot_c'])
        self.assertGreater(result.rot_c, ref['rot_y'])

        # the point lies on the hardening branch of the moment curve ...
        on_curve = ref['mc'].mom_y + (ref['mc'].mom_c - ref['mc'].mom_y) * (result.rot_c - ref['rot_y']) / (ref['rot_c'] - ref['rot_y'])
        self.assertAlmostEqual(result.mom_c / on_curve, 1., places=6)
        # ... and on the degrading shear envelope
        self.assertGreaterEqual(result.rot_c, ref['shear_rot_u'])
        on_envelope = ref['shear_mom_u'] + (ref['shear_mom_r'] - ref['shear_mom_u']) * (result.rot_c - ref['shear_rot_u']) / (ref['shear_rot_r'] - ref['shear_rot_u'])
        self.assertAlmostEqual(result.mom_c / on_envelope, 1., places=6)

    def test_intersection_with_the_degrading_shear_envelope(self):
        self._assert_ductile_shear(INTERSECTION, extended=False)

    def test_intersection_when_the_envelope_is_extended_past_residual_rotation(self):
        self._assert_ductile_shear(INTERSECTION_EXTENDED, extended=True)

    def test_shear_never_increases_capacity_over_the_grid(self):
        for length, ast, spacing, axial, direction, _ in snapshots.element_grid_keys():
            element = fx.make_element(length, Ast=ast, s=spacing)
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                with_shear = element.moment_rotation(End.I, direction, axial, True)
                without = element.moment_rotation(End.I, direction, axial, False)
            with self.subTest(L=length, Ast=ast, s=spacing, axial=axial, direction=direction.name):
                self.assertLessEqual(with_shear.mom_c, without.mom_c * (1 + 1e-9))
                self.assertLessEqual(with_shear.rot_c, without.rot_c * (1 + 1e-9))
                self.assertLessEqual(with_shear.mom_y, without.mom_y * (1 + 1e-9))


class ElementIdentityTests(unittest.TestCase):

    def setUp(self):
        self.section = fx.make_section()
        self.element = FrameElement(self.section, 2.004, fx.SETTINGS.moment_rotation)

    def test_length_is_rounded_to_two_decimals(self):
        self.assertEqual(self.element.length, 2.0)

    def test_plastic_hinge_length_uses_the_rounded_length(self):
        self.assertEqual(self.element.plastic_hinge_length(End.I), self.section.plastic_hinge_length(2.0))

    def test_both_ends_share_the_single_section(self):
        self.assertIs(self.element.section_at(End.I), self.section)
        self.assertIs(self.element.section_at(End.I), self.element.section_at(End.J))

    def test_equal_elements_have_equal_hash(self):
        twin = FrameElement(self.section, 2.0, fx.SETTINGS.moment_rotation)
        self.assertEqual(self.element, twin)
        self.assertEqual(hash(self.element), hash(twin))
        self.assertNotEqual(self.element, FrameElement(self.section, 2.5, fx.SETTINGS.moment_rotation))

    def test_results_are_served_by_the_module_level_cache(self):
        direction, axial = Direction.Positive, 12.34
        before = _moment_rotation.cache_info()
        first = self.element.moment_rotation(End.I, direction, axial)
        mid = _moment_rotation.cache_info()
        second = self.element.moment_rotation(End.J, direction, axial)
        after = _moment_rotation.cache_info()
        self.assertIs(first, second)
        self.assertEqual(mid.misses, before.misses + 1)
        self.assertEqual((after.misses, after.hits), (mid.misses, mid.hits + 1))

    def test_string_representation_includes_section_and_length(self):
        text = str(self.element)
        self.assertIn('section id      : beam', text)
        self.assertIn('L               : 2.0', text)

    def test_moment_rotation_returns_a_dataclass(self):
        self.assertIsInstance(self.element.moment_rotation(End.I, Direction.Positive, 0., False), MomentRotation)

    def test_column_and_beam_sections_work_in_elements(self):
        for section_type in (SectionType.Beam, SectionType.Column):
            result = fx.make_element(2.0, section_type).moment_rotation(End.I, Direction.Positive, 100., False)
            self.assertGreater(result.mom_c, result.mom_y)


class ElementGoldenTests(unittest.TestCase):

    def test_moment_rotation_grid_matches_golden(self):
        fx.assert_close(self, snapshots.element_grid_snapshot(), fx.load_golden('elements'), rtol=fx.RTOL_CLOSED_FORM)

    def test_golden_grid_reaches_every_failure_type(self):
        failures = {entry[4] for entry in fx.load_golden('elements').values()}
        self.assertEqual(failures, {int(f.value) for f in FailureType})


if __name__ == '__main__':
    unittest.main()
