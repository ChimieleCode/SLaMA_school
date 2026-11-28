"""
Tests of the loading of analysis files and of the structural JSON files.

New file, added during the refactor (not in the commit 23d2015 regression net):
- New file: covers `load_analysis`, `load_building` and `load_single_frame` of `src/io/files.py`.
"""
import tempfile
import unittest
from pathlib import Path

from src.io.files import load_analysis, load_building, load_single_frame
from src.io.schemas import AnalysisOptions
from tests.support import fixtures as fx


class LoadAnalysisTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text: str) -> Path:
        path = self.dir / 'analysis.yaml'
        path.write_text(text if 'kind:' in text else 'kind: multiframe\n' + text)
        return path

    def test_invalid_yaml_names_the_file(self):
        with self.assertRaisesRegex(ValueError, 'analysis.yaml'):
            load_analysis(self.write('input: [unclosed\n'))

    def test_missing_analysis_file(self):
        with self.assertRaisesRegex(FileNotFoundError, 'nope.yaml'):
            load_analysis(self.dir / 'nope.yaml')

    def test_kind_is_required_and_validated(self):
        path = self.dir / 'analysis.yaml'
        path.write_text('input: b.json\noutput:\n  results: r.json\n')
        with self.assertRaisesRegex(ValueError, 'kind'):
            load_analysis(path)
        path.write_text('kind: both\ninput: b.json\noutput:\n  results: r.json\n')
        with self.assertRaisesRegex(ValueError, 'kind'):
            load_analysis(path)

    def test_paths_are_relative_to_the_analysis_file(self):
        analysis = load_analysis(self.write(
            'input: data/b.json\noutput:\n  results: ../res/r.json\n  subassemblies: subs\n'))
        self.assertEqual(analysis.input, self.dir / 'data/b.json')
        self.assertEqual(analysis.outputs.results, self.dir / '../res/r.json')
        self.assertEqual(analysis.outputs.subassemblies, self.dir / 'subs')
        self.assertEqual(analysis.options, AnalysisOptions())

    def test_subassemblies_are_optional(self):
        analysis = load_analysis(self.write('input: b.json\noutput:\n  results: r.json\nanalysis:\n'))
        self.assertIsNone(analysis.outputs.subassemblies)

    def test_input_and_results_are_required(self):
        with self.assertRaisesRegex(ValueError, 'input'):
            load_analysis(self.write('output:\n  results: r.json\n'))
        with self.assertRaisesRegex(ValueError, 'results'):
            load_analysis(self.write('input: b.json\noutput: {}\n'))

    def test_unknown_keys_fail_loudly(self):
        with self.assertRaisesRegex(ValueError, 'outputs'):
            load_analysis(self.write('input: b.json\noutputs:\n  results: r.json\n'))

    def test_invalid_option_value_is_reported(self):
        with self.assertRaisesRegex(ValueError, 'mechanism'):
            load_analysis(self.write('input: b.json\noutput:\n  results: r.json\nanalysis:\n  mechanism: nope\n'))


class LoadDataKindTests(unittest.TestCase):

    def test_building_loader_rejects_a_single_frame_file(self):
        with self.assertRaisesRegex(ValueError, 'main.py'):
            load_building(fx.ROOT / 'examples' / 'single_frame' / 'frame.json')

    def test_single_frame_loader_rejects_a_building_file(self):
        with self.assertRaisesRegex(ValueError, 'main_multiframe.py'):
            load_single_frame(fx.sample_building_path('2'))

    def test_non_json_building_is_reported_with_its_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'b.json'
            path.write_text('{broken')
            with self.assertRaisesRegex(ValueError, 'b.json'):
                load_building(path)


if __name__ == '__main__':
    unittest.main()
