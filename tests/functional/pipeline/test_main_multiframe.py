"""
End-to-end tests of `main_multiframe.py`: every shipped input against its stored output, options, errors, CLI.

Added before the refactor as a regression net (commit 23d2015); changes since:
- Run through analysis YAML files (`run`, `analyze`) instead of `main(input, output, ...)`; new tests of
  file errors, `check_kind`, null cross capacity, analysis options, and the one-argument command line.
"""
import csv
import json
import runpy
import sys
import tempfile
import unittest
import warnings
from dataclasses import replace
from pathlib import Path

import yaml
from pydantic import ValidationError

import main_multiframe as mm
from src.capacity import beam_sidesway, column_sidesway, mixed_sidesway
from src.capacity.common import SubCapacity
from src.capacity.results import FrameCapacity
from src.elements.protocols import End
from src.enums import Direction, ElementType, MechanismType
from src.io.files import load_analysis, load_building
from src.settings import MECHANISMS
from tests.support import fixtures as fx

STORED_OUTPUTS = fx.ROOT / 'outputs'


def write_analysis(directory: Path, input_name: str, analysis: dict | None = None, subs: bool = False) -> Path:
    content = {'kind': 'multiframe', 'input': input_name, 'output': {'results': 'results/out.json'}}
    if subs:
        content['output']['subassemblies'] = 'subs'
    if analysis is not None:
        content['analysis'] = analysis
    path = directory / 'analysis.yaml'
    path.write_text(yaml.safe_dump(content))
    return path


def write_building(directory: Path, tag, mutate=None) -> str:
    data = fx.load_sample_input(tag)
    if mutate:
        mutate(data)
    (directory / 'building.json').write_text(json.dumps(data))
    return 'building.json'


def run_main(directory: Path, tag, mutate=None, analysis: dict | None = None, subs: bool = False) -> dict:
    """Runs the whole file-based pipeline on a copy of a sample input and returns the results JSON."""
    analysis_path = write_analysis(directory, write_building(directory, tag, mutate), analysis, subs)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        mm.run(analysis_path)
    return json.loads((directory / 'results' / 'out.json').read_text())


class EndToEndAgainstStoredOutputsTests(unittest.TestCase):
    """The strongest regression net: the whole pipeline must reproduce outputs/<tag>.json."""

    def test_every_shipped_input_reproduces_its_stored_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            for tag in fx.sample_tags():
                stored_path = STORED_OUTPUTS / f'{tag}.json'
                if not stored_path.exists():
                    continue
                with self.subTest(tag=tag):
                    analysis = load_analysis(fx.ANALYSES_DIR / f'{tag}.yaml')
                    self.assertEqual(analysis.outputs.results.resolve(), stored_path.resolve())
                    self.assertEqual(analysis.input.resolve(), fx.sample_building_path(tag).resolve())
                    target = replace(analysis.outputs, results=Path(tmp) / f'{tag}.json')
                    with warnings.catch_warnings():
                        warnings.simplefilter('ignore')
                        actual = mm.analyze(load_building(analysis.input), analysis.options, target)
                    self.assertEqual(json.loads(target.results.read_text())['tag'], int(tag))
                    fx.assert_close(self, json.loads(json.dumps(actual)), json.loads(stored_path.read_text()),
                                    rtol=fx.RTOL_SOLVER)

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
        for mechanism, label in ((MechanismType.ColumnSidesway, 'Column Sidesway'),
                                 (MechanismType.BeamSidesway, 'Beam Sidesway')):
            with self.subTest(mechanism=mechanism):
                result = run_main(self.dir, '2', analysis={'mechanism': mechanism.value})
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
        run_main(self.dir, '2', subs=True)
        validated = fx.validated_sample('2')
        expected = {f'main_frame_{i}.csv' for i in range(len(validated.frames.main_frames))}
        expected |= {f'cross_frame_{i}.csv' for i in range(len(validated.frames.cross_frames))}
        self.assertEqual({p.name for p in (self.dir / 'subs').iterdir()}, expected)

    def test_invalid_input_is_rejected_before_any_computation(self):
        bad = self.dir / 'bad'
        bad.mkdir(exist_ok=True)
        (bad / 'building.json').write_text(json.dumps({'tag': 1, 'frames': {}}))
        with self.assertRaises(ValidationError):
            mm.run(write_analysis(bad, 'building.json'))
        self.assertFalse((bad / 'results').exists())

    def test_cross_capacity_is_null_without_cross_frames(self):
        def drop_cross(data):
            data['frames']['cross_frames'] = []

        result = run_main(self.dir, '2', mutate=drop_cross)
        self.assertIsNone(result['cross_capacity'])
        self.assertIsNotNone(result['main_capacity'])

    def test_analysis_options_change_the_result(self):
        default = run_main(self.dir, '2')
        low = run_main(self.dir, '2', analysis={'subassembly': {'hierarchy': 'low'},
                                                'joints': {'cracking_rotation': 0.001}})
        self.assertNotEqual(low['main_capacity']['curve'], default['main_capacity']['curve'])


class FileErrorsTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_analysis_file(self):
        with self.assertRaisesRegex(FileNotFoundError, 'nope.yaml'):
            mm.run(self.dir / 'nope.yaml')

    def test_missing_building_file(self):
        with self.assertRaisesRegex(FileNotFoundError, 'absent.json'):
            mm.run(write_analysis(self.dir, 'absent.json'))

    def test_single_frame_file_is_rejected_with_a_hint(self):
        (self.dir / 'frame.json').write_text(json.dumps({'name': 'x', 'L': [0.]}))
        with self.assertRaisesRegex(ValueError, 'main.py'):
            mm.run(write_analysis(self.dir, 'frame.json'))

    def test_kind_of_another_entry_point_is_rejected(self):
        path = write_analysis(self.dir, 'building.json')
        path.write_text(path.read_text().replace('multiframe', 'single_frame'))
        with self.assertRaisesRegex(ValueError, 'single_frame'):
            mm.run(path)

    def test_mistyped_analysis_key_is_reported_by_name(self):
        path = write_analysis(self.dir, 'building.json', {'mechanizm': 'beam_sidesway'})
        with self.assertRaisesRegex(ValueError, 'mechanizm'):
            mm.run(path)


class MechanismTypeTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()

    def test_enum_values_match_the_cli_choices(self):
        self.assertEqual([m.value for m in MechanismType],
                         ['mixed_sidesway', 'no_shear_sidesway', 'column_sidesway', 'beam_sidesway', 'refined_sidesway',
                          'sub_stiffness_sidesway', 'integrated_sidesway'])

    def solve(self, mechanism):
        return MECHANISMS[mechanism](sub_factory=self.factory, frame=self.frame)

    def test_every_mechanism_type_has_a_strategy(self):
        self.assertEqual(set(MECHANISMS), set(MechanismType))

    def test_mixed_sidesway_considers_shear(self):
        expected = mixed_sidesway(sub_factory=self.factory, frame=self.frame, consider_shear_interaction=True)
        self.assertEqual(self.solve(MechanismType.MixedSidesway), expected)

    def test_no_shear_sidesway_ignores_shear(self):
        expected = mixed_sidesway(sub_factory=self.factory, frame=self.frame, consider_shear_interaction=False)
        self.assertEqual(self.solve(MechanismType.NoShearSway), expected)

    def test_column_and_beam_sidesway_match_their_functions(self):
        self.assertEqual(self.solve(MechanismType.ColumnSidesway),
                         column_sidesway(sub_factory=self.factory, frame=self.frame))
        self.assertEqual(self.solve(MechanismType.BeamSidesway),
                         beam_sidesway(sub_factory=self.factory, frame=self.frame))

    def test_unknown_mechanism_name_is_rejected(self):
        with self.assertRaises(ValueError):
            MechanismType('nonsense')


class SubassemblyExportHelpersTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.frame, cls.factory = fx.build_small_model()

    def test_hierarchy_helper_covers_every_non_base_node(self):
        hierarchy = mm.get_subassemby_hierarchy(self.factory, self.frame)
        self.assertEqual(sorted(hierarchy), list(range(self.frame.verticals, self.frame.get_node_count())))

    def test_capacity_table_has_one_record_per_node(self):
        table = mm.get_mixed_sidesway_capacities(self.factory, self.frame)
        self.assertEqual(len(table), self.frame.get_node_count())
        for record in table:
            self.assertIsInstance(record, SubCapacity)

    def test_base_nodes_report_the_column_capacity(self):
        table = mm.get_mixed_sidesway_capacities(self.factory, self.frame)
        for node in range(self.frame.verticals):
            sub = self.factory.get_subassembly(node)
            expected = sub.above_column.moment_rotation(End.I, Direction.Positive, axial=sub.axial)
            self.assertEqual(table[node].element, ElementType.Column)
            self.assertEqual(table[node].moment, expected.mom_c)
            self.assertEqual(table[node].yielding, expected.rot_y)
            self.assertEqual(table[node].ultimate, expected.rot_c)

    def test_upper_nodes_report_the_hierarchy(self):
        table = mm.get_mixed_sidesway_capacities(self.factory, self.frame)
        for node in range(self.frame.verticals, self.frame.get_node_count()):
            hierarchy = self.factory.get_subassembly(node).get_hierarchy()
            self.assertEqual(table[node].moment, hierarchy.beam_eq)
            self.assertEqual(table[node].element, hierarchy.weakest)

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
                validated_materials=validated.materials, mechanism=MECHANISMS[MechanismType.MixedSidesway], settings=fx.SETTINGS,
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
                validated_materials=validated.materials, mechanism=MECHANISMS[MechanismType.ColumnSidesway], settings=fx.SETTINGS, sub_export_path=target,
            )
            self.assertTrue(target.exists())


class CommandLineTests(unittest.TestCase):

    def run_script(self, *args):
        previous = sys.argv
        sys.argv = ['main_multiframe.py', *args]
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                runpy.run_path(str(fx.ROOT / 'main_multiframe.py'), run_name='__main__')
        finally:
            sys.argv = previous

    def run_cli(self, mechanism=None):
        with tempfile.TemporaryDirectory() as tmp:
            analysis = {'mechanism': mechanism} if mechanism else None
            path = write_analysis(Path(tmp), write_building(Path(tmp), '2'), analysis)
            with self.assertRaises(SystemExit) as raised:
                self.run_script(str(path))
            self.assertEqual(raised.exception.code, 0)
            return json.loads((Path(tmp) / 'results' / 'out.json').read_text())

    def test_script_runs_the_selected_mechanism(self):
        self.assertIn('Beam Sidesway', self.run_cli('beam_sidesway')['main_capacity']['name'])

    def test_script_defaults_to_mixed_sidesway(self):
        self.assertIn('Mixed Sidesway', self.run_cli()['main_capacity']['name'])

    def test_script_requires_the_analysis_file(self):
        with self.assertRaises(SystemExit) as raised:
            self.run_script()
        self.assertEqual(raised.exception.code, 2)

    def test_script_accepts_no_other_options(self):
        with self.assertRaises(SystemExit) as raised:
            self.run_script('a.yaml', '--mechanism', 'beam_sidesway')
        self.assertEqual(raised.exception.code, 2)

    def test_missing_file_exits_with_status_one_and_a_message(self):
        with self.assertRaises(SystemExit) as raised:
            self.run_script('nope.yaml')
        self.assertEqual(raised.exception.code, 1)


if __name__ == '__main__':
    unittest.main()
