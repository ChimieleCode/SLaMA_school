"""Executable record of source defects found while writing the suite.

Added before the refactor as a regression net (commit 23d2015), with every defect as an `expectedFailure`;
changes since: the tests of fixed defects became ordinary tests (validation, `id` alias, frame builder,
lowest stiffness, negative direction, legacy and damaged mechanisms, plotting, importable `main.py`);
the `ElementCollection` tests were dropped with the class. Four expected failures remain
(IS-D/IS-V inputs and the batch script).

Each test asserts the CORRECT behaviour and is marked expectedFailure, so it passes while the
defect exists and turns into an "unexpected success" (a failure) the moment it is fixed. When that
happens: remove the decorator, delete the matching shim from tests/support/compat.py if there is
one, regenerate golden data only if numbers changed on purpose, and update
.github/copilot-instructions.md.
"""
import contextlib
import io
import re
import unittest
import warnings

from pydantic import ValidationError

from src.capacity.results import FrameCapacity
from src.elements.frame_element import FrameElementFactory
from src.enums import Direction, SectionType
from src.frame import build_regular_frame
from src.frame.graph import Graph
from src.frame.sections import FrameSections
from src.io.mappers import to_frame_geometry
from src.io.schemas.frame_input import Regular2DFrameInput
from src.subassembly import UnsupportedGeometryError, lowest_stiffness
from tests.support import compat
from tests.support import fixtures as fx


class ShimStatusTests(unittest.TestCase):
    """Documents which compatibility shims this checkout needs; update when a defect is fixed."""

    def test_shims_in_use_are_exactly_the_known_ones(self):
        self.assertEqual(set(compat.APPLIED), set())


class InputFormatTests(unittest.TestCase):

    def test_shipped_inputs_validate_as_written(self):
        fx.validated_sample('2')

    def test_package_exports_the_validators(self):
        from src.io import schemas as validation
        self.assertTrue(hasattr(validation, 'Regular2DFrameInput'))      # main.py imports it from here

    def test_unsorted_heights_raise_a_validation_error(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValidationError):
            Regular2DFrameInput(**{**fx.SMALL_FRAME, 'H': [6., 3.]})

    def test_unsorted_lengths_raise_a_validation_error(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValidationError):
            Regular2DFrameInput(**{**fx.SMALL_FRAME, 'L': [0., 8., 4.]})


class FrameBuilderTests(unittest.TestCase):

    def test_frame_builder_builds_the_frame_without_any_shim(self):
        fx.build_small_model()


class GraphDefectTests(unittest.TestCase):

    def test_node_added_to_the_graph_can_be_queried(self):
        graph = Graph(3)
        graph.add_node()
        self.assertEqual(graph.get_node_elements(3), [])


class SubassemblyDefectTests(unittest.TestCase):

    def test_internal_node_rejects_beams_of_different_depth(self):
        sections = FrameSections(
            columns=(fx.make_section(SectionType.Column),),
            beams=(fx.make_section(SectionType.Beam, name='B0', h=0.5),
                   fx.make_section(SectionType.Beam, name='B1', h=0.3))
        )
        frame = build_regular_frame(to_frame_geometry(fx.small_frame_input(beams=[[0, 1], [0, 1]])), sections, FrameElementFactory(fx.SETTINGS.moment_rotation))
        with self.assertRaises(UnsupportedGeometryError):
            fx.make_factory(frame).get_subassembly(4)

    def test_lowest_stiffness_algorithm_works(self):
        _, factory = fx.build_small_model()
        self.assertGreater(lowest_stiffness(factory.get_subassembly(4)), 0)

    def test_stiffness_dispatch_supports_the_low_setting(self):
        _, factory = fx.build_small_model(stiffness=lowest_stiffness)
        self.assertGreater(factory.get_subassembly(4).get_stiffness(), 0)


class CapacityDefectTests(unittest.TestCase):

    def test_mixed_sidesway_is_symmetric_on_a_symmetric_frame(self):
        # the column bracket must follow the push direction, otherwise brentq finds no sign change
        from src.capacity import mixed_sidesway
        frame, factory = fx.build_small_model()
        positive = mixed_sidesway(sub_factory=factory, frame=frame, direction=Direction.Positive)
        negative = mixed_sidesway(sub_factory=factory, frame=frame, direction=Direction.Negative)
        for pos, neg in zip(positive.base_shear + positive.disp, negative.base_shear + negative.disp, strict=True):
            self.assertAlmostEqual(pos, neg, places=6)

    def test_legacy_capacity_modules_run_on_the_current_data_model(self):
        from src.capacity import mixed_sidesway_low_yielding
        frame, factory = fx.build_small_model()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', PendingDeprecationWarning)
            mixed_sidesway_low_yielding(factory, frame)

    def test_damaged_capacity_modules_run_on_the_current_data_model(self):
        from src.capacity import damaged_mixed_sidesway
        frame, factory = fx.build_small_model()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', PendingDeprecationWarning)
            damaged_mixed_sidesway(factory, frame, drift=0.01)


class PerformanceDefectTests(unittest.TestCase):

    @unittest.expectedFailure
    def test_isd_is_computable_for_pipeline_capacity_curves(self):
        from src.capacity import mixed_sidesway
        from src.performance import compute_ISD
        from tests.accuracy.hazard.test_ntc2018 import hazard
        frame, factory = fx.build_small_model()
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

    def test_base_shear_plot_accepts_a_frame_capacity(self):
        import matplotlib.pyplot as plt

        from src.plotting.capacity_curves import plot_base_shear
        capacity = FrameCapacity(name='x', mass=1., disp=[0., 1., 2.], base_shear=[0., 5., 5.])
        try:
            plot_base_shear([capacity], colors=['r'])                       # reads .yielding / .ultimate
        finally:
            plt.close('all')


class ScriptDefectTests(unittest.TestCase):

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


if __name__ == '__main__':
    unittest.main()
