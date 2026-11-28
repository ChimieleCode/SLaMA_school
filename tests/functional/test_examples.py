"""
Tests that the shipped examples (`examples/`) run end-to-end with `main.py` and `main_multiframe.py`.

New file, added during the refactor (not in the commit 23d2015 regression net):
- New file: the examples and the single-frame entry point did not exist.
"""
import json
import shutil
import tempfile
import unittest
import warnings
from pathlib import Path

import main as single_frame_main
import main_multiframe
from src.enums import MechanismType
from src.io.files import load_building, load_single_frame
from tests.support import fixtures as fx

EXAMPLES = fx.ROOT / 'examples'


class ExamplesTests(unittest.TestCase):
    """The shipped examples run end-to-end; they are copied so that no result lands in the repository."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def copy(self, name: str) -> Path:
        target = self.dir / name
        shutil.copytree(EXAMPLES / name, target)
        return target / 'analysis.yaml'

    def run_quietly(self, run, analysis: Path) -> dict:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            return run(analysis)

    def test_multiframe_example_produces_main_and_cross_capacities(self):
        analysis = self.copy('multiframe')
        results = self.run_quietly(main_multiframe.run, analysis)
        written = json.loads((analysis.parent / 'results' / 'capacity.json').read_text())
        self.assertEqual(set(written), {'tag', 'main_capacity', 'cross_capacity', 'masses'})
        self.assertEqual(written['tag'], results['tag'])
        for key in ('main_capacity', 'cross_capacity'):
            self.assertGreater(written[key]['mass'], 0.)
            self.assertGreaterEqual(len(written[key]['curve']), 3)

    def test_multiframe_example_with_subassembly_csv(self):
        analysis = self.copy('multiframe')
        analysis.write_text(analysis.read_text().replace('subassemblies: null', 'subassemblies: subs'))
        self.run_quietly(main_multiframe.run, analysis)
        self.assertEqual(sorted(p.name for p in (analysis.parent / 'subs').iterdir()),
                         ['cross_frame_0.csv', 'main_frame_0.csv'])

    def test_multiframe_example_mechanisms_all_run(self):
        analysis = self.copy('multiframe')
        text = analysis.read_text()
        for mechanism in MechanismType:
            with self.subTest(mechanism=mechanism.value):
                analysis.write_text(text.replace('mechanism: mixed_sidesway', f'mechanism: {mechanism.value}'))
                self.assertGreater(self.run_quietly(main_multiframe.run, analysis)['main_capacity']['mass'], 0.)

    def test_single_frame_example_produces_a_capacity(self):
        analysis = self.copy('single_frame')
        results = self.run_quietly(single_frame_main.run, analysis)
        written = json.loads((analysis.parent / 'results' / 'capacity.json').read_text())
        self.assertEqual(set(written), {'name', 'capacity', 'mass'})
        self.assertEqual(written['name'], results['name'])
        self.assertIn('Column Sidesway', written['capacity']['name'])
        self.assertGreaterEqual(len(written['capacity']['curve']), 3)
        self.assertAlmostEqual(written['mass'], sum(load_single_frame(analysis.parent / 'frame.json').m))

    def test_examples_data_files_validate(self):
        load_building(EXAMPLES / 'multiframe' / 'building.json')
        load_single_frame(EXAMPLES / 'single_frame' / 'frame.json')

    def test_wrong_entry_point_for_the_data_kind_fails_clearly(self):
        with self.assertRaisesRegex(ValueError, 'run it with main_multiframe.py'):
            single_frame_main.run(EXAMPLES / 'multiframe' / 'analysis.yaml')
        with self.assertRaisesRegex(ValueError, 'run it with main.py'):
            main_multiframe.run(EXAMPLES / 'single_frame' / 'analysis.yaml')


if __name__ == '__main__':
    unittest.main()
