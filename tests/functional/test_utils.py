import json
import tempfile
import unittest
from pathlib import Path

from model import config
from src.utils import (
    analytical_intersection,
    export_to_json,
    import_configuration,
    import_from_json,
    intersection,
)


class JsonRoundTripTests(unittest.TestCase):

    def test_export_then_import_returns_same_data(self):
        data = {'a': 1, 'b': [1.5, 2.5], 'c': {'d': 'text'}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'data.json'
            export_to_json(path, data)
            self.assertEqual(import_from_json(path), data)

    def test_export_writes_indented_utf8_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'data.json'
            export_to_json(path, {'name': 'città'})
            text = path.read_text(encoding='utf-8')
        self.assertIn('città', text)
        self.assertIn('\n    "name"', text)

    def test_import_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            import_from_json(Path('/nonexistent/slama.json'))

    def test_import_invalid_json_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.json'
            path.write_text('{not json')
            with self.assertRaises(json.JSONDecodeError):
                import_from_json(path)


class ImportConfigurationTests(unittest.TestCase):

    def test_returns_plain_dict_without_object_hook(self):
        cfg = import_configuration(config.CONFIG_PATH)
        self.assertEqual(set(cfg), {'nodes', 'element_settings', 'subassembly_settings'})
        self.assertEqual(cfg['nodes']['compression_kj_value'], 0.6)

    def test_object_hook_receives_top_level_keys_as_kwargs(self):
        cfg = import_configuration(config.CONFIG_PATH, object_hook=config.MNINTConfig)
        self.assertIsInstance(cfg, config.MNINTConfig)

    def test_reads_arbitrary_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'c.yaml'
            path.write_text('a: 1\nb:\n  - 2\n  - 3\n')
            self.assertEqual(import_configuration(path), {'a': 1, 'b': [2, 3]})


class AnalyticalIntersectionTests(unittest.TestCase):
    # Closed form: f1(x) = x, f2(x) = 10 - x cross at x = 5, y = 5.

    def test_finds_root_without_sign_hint(self):
        x = analytical_intersection(1., lambda v: v, lambda v: 10. - v)
        self.assertAlmostEqual(x, 5., places=9)

    def test_positive_sign_searches_above_initial_guess(self):
        x = analytical_intersection(1., lambda v: v, lambda v: 10. - v, sign=1)
        self.assertAlmostEqual(x, 5., places=9)

    def test_negative_sign_searches_below_initial_guess(self):
        # f1 = -x, f2 = x + 10 cross at x = -5 where y = 5
        x = analytical_intersection(-1., lambda v: -v, lambda v: v + 10., sign=-1)
        self.assertAlmostEqual(x, -5., places=9)

    def test_nonlinear_intersection(self):
        # x^2 = 9 for x>0 -> x = 3, y = 9
        x = analytical_intersection(1., lambda v: v ** 2, lambda v: 9. + 0 * v, sign=1)
        self.assertAlmostEqual(x, 3., places=9)

    def test_negative_ordinate_at_intersection_raises_value_error(self):
        # cross at x = 5 but y = -5
        with self.assertRaisesRegex(ValueError, 'y < 0'):
            analytical_intersection(0., lambda v: v - 10., lambda v: -v)

    def test_no_sign_change_in_bracket_raises_value_error(self):
        with self.assertRaises(ValueError):
            analytical_intersection(0., lambda v: v + 1., lambda v: v, bracket_size=10.)

    def test_bracket_size_limits_search(self):
        # root at x = 5 is outside [0, 2]
        with self.assertRaises(ValueError):
            analytical_intersection(0., lambda v: v, lambda v: 10. - v, sign=1, bracket_size=2.)

    def test_unknown_sign_value_behaves_as_two_sided(self):
        x = analytical_intersection(1., lambda v: v, lambda v: 10. - v, sign=0)
        self.assertAlmostEqual(x, 5., places=9)


class CurveIntersectionTests(unittest.TestCase):

    def test_crossing_lines(self):
        x, y = intersection([0., 10.], [0., 10.], [0., 10.], [10., 0.])
        self.assertAlmostEqual(x, 5., places=9)
        self.assertAlmostEqual(y, 5., places=9)

    def test_horizontal_line_hits_ramp(self):
        x, y = intersection([0., 10.], [0., 10.], [0., 10.], [5., 5.])
        self.assertAlmostEqual(x, 5., places=9)
        self.assertAlmostEqual(y, 5., places=9)

    def test_crossing_on_flat_part_of_polyline(self):
        # curve 1 is 2x up to x=1 then flat at 2; curve 2 is 3.5 - x -> crossing at (1.5, 2)
        x, y = intersection([0., 1., 3.], [0., 2., 2.], [0., 3.], [3.5, 0.5])
        self.assertAlmostEqual(x, 1.5, places=9)
        self.assertAlmostEqual(y, 2., places=9)

    def test_parallel_curves_do_not_intersect(self):
        self.assertIsNone(intersection([0., 10.], [0., 10.], [0., 10.], [1., 11.]))

    def test_curves_over_disjoint_ranges_raise(self):
        with self.assertRaises(ValueError):
            intersection([0., 1.], [0., 1.], [2., 3.], [0., 1.])

    def test_domain_is_restricted_to_the_common_range(self):
        # curve 1: y = x on [0, 10]; curve 2: y = 10 - x on [4, 10] -> crossing (5, 5)
        x, y = intersection([0., 10.], [0., 10.], [4., 10.], [6., 0.])
        self.assertAlmostEqual(x, 5., places=9)
        self.assertAlmostEqual(y, 5., places=9)

    def test_crossing_outside_the_common_range_is_ignored(self):
        # y = x and y = 10 - x cross at x = 5, but curve 2 only exists on [6, 10]
        self.assertIsNone(intersection([0., 10.], [0., 10.], [6., 10.], [4., 0.]))


if __name__ == '__main__':
    unittest.main()
