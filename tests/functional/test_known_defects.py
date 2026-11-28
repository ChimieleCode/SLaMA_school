"""Executable record of source defects found while writing the suite.

Each test asserts the CORRECT behaviour and is marked expectedFailure, so it passes while the
defect exists and turns into an "unexpected success" (a failure) the moment it is fixed. When that
happens: remove the decorator, delete the matching shim from tests/support/compat.py if there is
one, regenerate golden data only if numbers changed on purpose, and update
.github/copilot-instructions.md.
"""
import contextlib
import io
import json
import re
import unittest
import warnings

from pydantic import ValidationError

import src.subassembly as sa
from model.data_models import FrameCapacity
from model.enums import Direction, SectionType
from model.validation.frame_input import Regular2DFrameInput
from model.validation.input_validation import MultiFrameInput
from src.collections import ElementCollection, SectionCollection
from src.elements.basic_element import BasicElement
from src.frame import RegularFrameBuilder
from src.frame.graph import Graph
from tests.support import compat
from tests.support import fixtures as fx


class ShimStatusTests(unittest.TestCase):
    """Documents which compatibility shims this checkout needs; update when a defect is fixed."""

    def test_shims_in_use_are_exactly_the_known_ones(self):
        self.assertEqual(set(compat.APPLIED), {
            'plotting_imports_missing_src_capacity_capacity',
        })


class InputFormatTests(unittest.TestCase):

    def test_shipped_inputs_validate_as_written(self):
        MultiFrameInput(**json.loads((fx.INPUTS_DIR / '2.json').read_text()))

    def test_package_exports_the_validators(self):
        from model import validation
        self.assertTrue(hasattr(validation, 'Regular2DFrameInput'))      # main.py imports it from here

    def test_unsorted_heights_raise_a_validation_error(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValidationError):
            Regular2DFrameInput(**{**fx.SMALL_FRAME, 'H': [6., 3.]})

    def test_unsorted_lengths_raise_a_validation_error(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValidationError):
            Regular2DFrameInput(**{**fx.SMALL_FRAME, 'L': [0., 8., 4.]})


class CollectionDefectTests(unittest.TestCase):

    def test_frame_builder_and_collection_agree_on_method_names(self):
        self.assertFalse(hasattr(ElementCollection, 'add_column_element'))
        fx.build_small_model()      # builds the frame without any shim

    def test_element_added_after_reset_is_stored(self):
        collection = ElementCollection()
        section = fx.make_section(SectionType.Column)
        collection.add_column(section, 2.0, BasicElement)
        collection.reset()
        collection.add_column(section, 2.0, BasicElement)
        self.assertEqual(len(collection.get_columns()), 1)


class GraphDefectTests(unittest.TestCase):

    def test_node_added_to_the_graph_can_be_queried(self):
        graph = Graph(3)
        graph.add_node()
        self.assertEqual(graph.get_node_elements(3), [])


class SubassemblyDefectTests(unittest.TestCase):

    def test_internal_node_rejects_beams_of_different_depth(self):
        sections = SectionCollection()
        sections.add_beam(fx.make_section(SectionType.Beam, name='B0', h=0.5))
        sections.add_beam(fx.make_section(SectionType.Beam, name='B1', h=0.3))
        sections.add_column(fx.make_section(SectionType.Column))
        builder = RegularFrameBuilder(fx.small_frame_input(beams=[[0, 1], [0, 1]]), sections, BasicElement)
        builder.build_frame()
        with self.assertRaises(AssertionError):
            sa.SubassemblyFactory(builder.get_frame()).get_subassembly(4)

    def test_lowest_stiffness_algorithm_works(self):
        _, factory, _ = fx.build_small_model()
        self.assertGreater(sa.get_low_stiffness(factory.get_subassembly(4)), 0)

    def test_stiffness_dispatch_supports_the_low_setting(self):
        _, factory, _ = fx.build_small_model()
        with fx.override_subassembly_cfg(sub_stiffness='low'):
            self.assertGreater(factory.get_subassembly(4).get_stiffness(), 0)


class CapacityDefectTests(unittest.TestCase):

    @unittest.expectedFailure
    def test_mixed_sidesway_supports_negative_direction(self):
        # brentq bracket has no sign change for every sample frame
        from src.capacity import mixed_sidesway
        frame, factory, _ = fx.build_small_model()
        mixed_sidesway(sub_factory=factory, frame=frame, direction=Direction.Negative)

    @unittest.expectedFailure
    def test_legacy_capacity_modules_run_on_the_current_data_model(self):
        from src.capacity import mixed_sidesway_low_yielding
        frame, factory, _ = fx.build_small_model()
        mixed_sidesway_low_yielding(factory, frame)

    @unittest.expectedFailure
    def test_damaged_capacity_modules_run_on_the_current_data_model(self):
        from src.capacity import damaged_mixed_sidesway
        frame, factory, _ = fx.build_small_model()
        damaged_mixed_sidesway(factory, frame, drift=0.01)


class PerformanceDefectTests(unittest.TestCase):

    @unittest.expectedFailure
    def test_isd_is_computable_for_pipeline_capacity_curves(self):
        from src.capacity import mixed_sidesway
        from src.performance import compute_ISD
        from tests.accuracy.hazard.test_ntc2018 import hazard
        frame, factory, _ = fx.build_small_model()
        capacity = mixed_sidesway(sub_factory=factory, frame=frame)        # first point is (0, 0)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            self.assertGreater(compute_ISD(capacity, hazard()), 0.)

    @unittest.expectedFailure
    def test_isv_is_computable_when_displacements_are_plain_floats(self):
        from src.performance import compute_ISV
        from tests.accuracy.hazard.test_ntc2018 import hazard
        capacity = FrameCapacity(name='x', mass=100., disp=[0., 0.03, 0.08], base_shear=[0., 50., 50.])
        compute_ISV(capacity, hazard())                                     # ZeroDivisionError on disp[-1] / disp[0]


class PlottingDefectTests(unittest.TestCase):

    @unittest.expectedFailure
    def test_base_shear_plot_accepts_a_frame_capacity(self):
        import matplotlib.pyplot as plt

        from src.plotting.capacity_curves import plot_base_shear
        capacity = FrameCapacity(name='x', mass=1., disp=[0., 1., 2.], base_shear=[0., 5., 5.])
        try:
            plot_base_shear([capacity], colors=['r'])                       # reads .yielding / .ultimate
        finally:
            plt.close('all')


class ScriptDefectTests(unittest.TestCase):

    @unittest.expectedFailure
    def test_legacy_main_script_is_importable(self):
        import importlib
        importlib.import_module('main')

    @unittest.expectedFailure
    def test_batch_script_only_uses_flags_defined_by_the_cli(self):
        used = set(re.findall(r'--[a-z_]+', (fx.ROOT / 'run_batch.sh').read_text()))
        defined = set(re.findall(r"'(--[a-z_]+)'", (fx.ROOT / 'main_multiframe.py').read_text()))
        self.assertLessEqual(used, defined)

    @unittest.expectedFailure
    def test_batch_script_reads_the_existing_inputs_folder(self):
        # the folder is `Inputs/`; the script reads `inputs/` (hidden on case-insensitive file systems)
        names = {path.name for path in fx.ROOT.iterdir()}
        declared = re.search(r'input_dir="([^"]+)"', (fx.ROOT / 'run_batch.sh').read_text()).group(1)
        self.assertIn(declared, names)

    @unittest.expectedFailure
    def test_cli_forwards_the_subs_option(self):
        cli = (fx.ROOT / 'main_multiframe.py').read_text()
        self.assertIn('export_subs_folder=', cli.split("if __name__ == '__main__':")[1])


if __name__ == '__main__':
    unittest.main()
