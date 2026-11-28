import csv
import json
import runpy
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

from pydantic import ValidationError

import main_multiframe as mm
from model.data_models import FrameCapacity
from model.enums import Direction, ElementType
from src.capacity import beam_sidesway, column_sidesway, mixed_sidesway
from tests.support import fixtures as fx

STORED_OUTPUTS = fx.ROOT / 'outputs'


def write_input(directory: Path, tag, mutate=None) -> Path:
    data = fx.load_sample_input(tag)
    if mutate:
        mutate(data)
    path = directory / f'in_{tag}.json'
    path.write_text(json.dumps(data))
    return path


def run_main(directory: Path, tag, **kwargs) -> dict:
    out = directory / f'out_{tag}.json'
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        mm.main(write_input(directory, tag, kwargs.pop('mutate', None)), out, **kwargs)
    return json.loads(out.read_text())


class EndToEndAgainstStoredOutputsTests(unittest.TestCase):
    """The strongest regression net: the whole pipeline must reproduce outputs/<tag>.json."""

    def test_every_shipped_input_reproduces_its_stored_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            for tag in fx.sample_tags():
                stored_path = STORED_OUTPUTS / f'{tag}.json'
                if not stored_path.exists():
                    continue
                with self.subTest(tag=tag):
                    actual = run_main(Path(tmp), tag)
                    fx.assert_close(self, actual, json.loads(stored_path.read_text()), rtol=fx.RTOL_SOLVER)

    def test_stored_outputs_exist_for_every_input(self):
        missing = [t for t in fx.sample_tags() if not (STORED_OUTPUTS / f'{t}.json').exists()]
        self.assertEqual(missing, [])


class MainBehaviourTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.result = run_main(cls.dir, '2')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_output_has_the_documented_keys(self):
        self.assertEqual(set(self.result), {'tag', 'main_capacity', 'cross_capacity', 'masses'})
        self.assertEqual(self.result['tag'], 2)

    def test_masses_are_passed_through(self):
        self.assertEqual(self.result['masses'], fx.load_sample_input('2')['masses'])

    def test_capacity_blocks_have_name_mass_and_curve(self):
        for key in ('main_capacity', 'cross_capacity'):
            with self.subTest(key=key):
                self.assertEqual(set(self.result[key]), {'name', 'mass', 'curve'})
                self.assertGreater(self.result[key]['mass'], 0.)
                self.assertGreaterEqual(len(self.result[key]['curve']), 3)

    def test_curve_starts_at_the_origin(self):
        self.assertEqual(self.result['main_capacity']['curve'][0], [0., 0.])

    def test_names_concatenate_the_contributing_frames(self):
        main_frames = len(fx.validated_sample('2').frames.main_frames)
        self.assertEqual(self.result['main_capacity']['name'].count('Mixed Sidesway'), main_frames)

    def test_mechanism_argument_changes_the_curve_name(self):
        for mechanism, label in ((mm.MechanismType.ColumnSidesway, 'Column Sidesway'),
                                 (mm.MechanismType.BeamSidesway, 'Beam Sidesway')):
            with self.subTest(mechanism=mechanism):
                result = run_main(self.dir, '2', mechanism=mechanism.get_mechanism())
                self.assertIn(label, result['main_capacity']['name'])

    def test_frame_counts_scale_mass_and_strength(self):
        def set_counts(count):
            def mutate(data):
                for group in ('main_frames', 'cross_frames'):
                    for entry in data['frames'][group]:
                        entry[1] = count
            return mutate

        one = run_main(self.dir, '2', mutate=set_counts(1))
        three = run_main(self.dir, '2', mutate=set_counts(3))
        for key in ('main_capacity', 'cross_capacity'):
            with self.subTest(key=key):
                self.assertAlmostEqual(three[key]['mass'] / one[key]['mass'], 3., places=9)
                for (d1, v1), (d3, v3) in zip(one[key]['curve'], three[key]['curve']):
                    self.assertEqual(d1, d3)
                    self.assertAlmostEqual(v3, 3. * v1, delta=1e-9 * max(1., abs(v3)))

    def test_exporting_subassemblies_writes_one_csv_per_frame(self):
        folder = self.dir / 'subs'
        folder.mkdir(exist_ok=True)
        run_main(self.dir, '2', export_subs_folder=folder)
        validated = fx.validated_sample('2')
        expected = {f'main_frame_{i}.csv' for i in range(len(validated.frames.main_frames))}
        expected |= {f'cross_frame_{i}.csv' for i in range(len(validated.frames.cross_frames))}
        self.assertEqual({p.name for p in folder.iterdir()}, expected)

    def test_invalid_input_is_rejected_before_any_computation(self):
        bad = self.dir / 'bad.json'
        bad.write_text(json.dumps({'tag': 1}))
        with self.assertRaises(ValidationError):
            mm.main(bad, self.dir / 'never.json')
        self.assertFalse((self.dir / 'never.json').exists())


class MechanismTypeTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory, _ = fx.build_small_model()

    def test_enum_values_match_the_cli_choices(self):
        self.assertEqual([m.value for m in mm.MechanismType],
                         ['mixed_sidesway', 'no_shear_sidesway', 'column_sidesway', 'beam_sidesway'])

    def solve(self, mechanism):
        return mechanism.get_mechanism()(sub_factory=self.factory, frame=self.frame)

    def test_mixed_sidesway_considers_shear(self):
        expected = mixed_sidesway(sub_factory=self.factory, frame=self.frame, consider_shear_interaction=True)
        self.assertEqual(self.solve(mm.MechanismType.MixedSidesway), expected)

    def test_no_shear_sidesway_ignores_shear(self):
        expected = mixed_sidesway(sub_factory=self.factory, frame=self.frame, consider_shear_interaction=False)
        self.assertEqual(self.solve(mm.MechanismType.NoShearSway), expected)

    def test_column_and_beam_sidesway_map_to_their_functions(self):
        self.assertIs(mm.MechanismType.ColumnSidesway.get_mechanism(), column_sidesway)
        self.assertIs(mm.MechanismType.BeamSidesway.get_mechanism(), beam_sidesway)

    def test_unknown_mechanism_name_is_rejected(self):
        with self.assertRaises(ValueError):
            mm.MechanismType('nonsense')


class SubassemblyExportHelpersTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory, _ = fx.build_small_model()

    def test_hierarchy_helper_covers_every_non_base_node(self):
        hierarchy = mm.get_subassemby_hierarchy(self.factory, self.frame)
        self.assertEqual(sorted(hierarchy), list(range(self.frame.verticals, self.frame.get_node_count())))

    def test_capacity_table_has_one_record_per_node(self):
        table = mm.get_mixed_sidesway_capacities(self.factory, self.frame)
        self.assertEqual(len(table), self.frame.get_node_count())
        for record in table:
            self.assertEqual(set(record), {'moment', 'yielding', 'ultimate', 'element'})

    def test_base_nodes_report_the_column_capacity(self):
        table = mm.get_mixed_sidesway_capacities(self.factory, self.frame)
        for node in range(self.frame.verticals):
            sub = self.factory.get_subassembly(node)
            expected = sub.above_column.moment_rotation(Direction.Positive, axial=sub.axial)
            self.assertEqual(table[node]['element'], ElementType.Column)
            self.assertEqual(table[node]['moment'], expected.mom_c)
            self.assertEqual(table[node]['yielding'], expected.rot_y)
            self.assertEqual(table[node]['ultimate'], expected.rot_c)

    def test_upper_nodes_report_the_hierarchy(self):
        table = mm.get_mixed_sidesway_capacities(self.factory, self.frame)
        for node in range(self.frame.verticals, self.frame.get_node_count()):
            hierarchy = self.factory.get_subassembly(node).get_hierarchy()
            self.assertEqual(table[node]['moment'], hierarchy.beam_eq)
            self.assertEqual(table[node]['element'], hierarchy.weakest)

    def test_csv_export_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'subs.csv'
            mm.export_subassemblies_as_csv(path, self.factory, self.frame)
            with open(path, newline='') as handle:
                rows = list(csv.reader(handle))
        self.assertEqual(rows[0], ['sub', 'M', 'y', 'u', 'el'])
        self.assertEqual(len(rows), 1 + self.frame.get_node_count())
        self.assertEqual([r[0] for r in rows[1:]], [str(n) for n in range(self.frame.get_node_count())])
        self.assertEqual({r[4] for r in rows[1:self.frame.verticals + 1]}, {'column'})


class ComputeCapacityCurveTests(unittest.TestCase):

    def test_returns_a_frame_capacity_for_each_frame(self):
        validated = fx.validated_sample('2')
        _, frame_input, _ = next(fx.iter_sample_frames(validated))
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            capacity = mm.compute_capacity_curve(
                validated_sections=validated.sections, validated_frame=frame_input,
                validated_materials=validated.materials, mechanism=mixed_sidesway,
            )
        self.assertIsInstance(capacity, FrameCapacity)

    def test_subassembly_export_is_optional(self):
        validated = fx.validated_sample('2')
        _, frame_input, _ = next(fx.iter_sample_frames(validated))
        with tempfile.TemporaryDirectory() as tmp, warnings.catch_warnings():
            warnings.simplefilter('ignore')
            target = Path(tmp) / 'one.csv'
            mm.compute_capacity_curve(
                validated_sections=validated.sections, validated_frame=frame_input,
                validated_materials=validated.materials, mechanism=column_sidesway, sub_export_path=target,
            )
            self.assertTrue(target.exists())


class CommandLineTests(unittest.TestCase):

    def run_cli(self, *args):
        previous = sys.argv
        sys.argv = ['main_multiframe.py', *args]
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                runpy.run_path(str(fx.ROOT / 'main_multiframe.py'), run_name='__main__')
        finally:
            sys.argv = previous

    def test_cli_runs_the_selected_mechanism(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = write_input(Path(tmp), '2')
            target = Path(tmp) / 'cli_out.json'
            self.run_cli('--input', str(source), '--output', str(target), '--mechanism', 'beam_sidesway')
            self.assertIn('Beam Sidesway', json.loads(target.read_text())['main_capacity']['name'])

    def test_cli_defaults_to_mixed_sidesway(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = write_input(Path(tmp), '2')
            target = Path(tmp) / 'cli_out.json'
            self.run_cli('--input', str(source), '--output', str(target))
            self.assertIn('Mixed Sidesway', json.loads(target.read_text())['main_capacity']['name'])

    def test_cli_requires_input_and_output(self):
        with self.assertRaises(SystemExit):
            self.run_cli('--input', 'x.json')

    def test_cli_rejects_unknown_mechanisms(self):
        with self.assertRaises(SystemExit):
            self.run_cli('--input', 'a', '--output', 'b', '--mechanism', 'nope')


if __name__ == '__main__':
    unittest.main()
