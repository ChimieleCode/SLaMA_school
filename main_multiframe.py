"""
Capacity curves of the frames of a building, from an analysis file to a results JSON file.

Usage (from any folder):

    python main_multiframe.py path/to/analysis.yaml

The analysis YAML (`kind: multiframe`) names the building JSON file (see `examples/multiframe/`),
the output locations and, optionally, every analysis option (mechanism, push direction, algorithms
and joint parameters); see `examples/multiframe/analysis.yaml` for the full list. Nothing else is
configured on the command line.

The results JSON holds `tag`, `main_capacity`, `cross_capacity` (null without cross frames) and
`masses`; each capacity holds the name, the effective mass [t] and the curve of
(displacement [m], base shear [kN]). When `output.subassemblies` is set, one CSV per frame
(`main_frame_<i>.csv`, `cross_frame_<i>.csv`) with the moment [kNm], yielding and ultimate
rotations [rad] and critical element of every node is written there.

Changes from Michele's original implementation (commit 1a29efe):
- Command line: `--input`, `--output`, `--subs` and `--mechanism` are replaced by one analysis YAML
  file (`run`, `analyze`, `cli`). `--subs` was parsed but never passed to `main()`; it is now
  `output.subassemblies`, and the CSV export works.
- Composition root: `AnalysisSettings.from_options` builds the strategies and `compute_capacity_curve`
  injects them into the element factory, `SubassemblyFactory` and the mechanism; `config.yaml` is not read.
- Validated input is mapped with `src.io.mappers` and files are read with `src.io.files`, replacing
  `Steel(**validated.__dict__)`, `BasicSectionCollectionBuilder` and `src.utils.import_from_json`.
- `MechanismType` moved to `src/enums.py` and `get_mechanism` to `src.settings.MECHANISMS`.
- A building without cross frames writes `cross_capacity: null` (it raised `IndexError`), and the push
  direction is selectable; both mechanisms and the CSV export follow it.
- The subassembly CSV reuses `node_capacities` instead of a dict-based copy of the mixed sidesway loop;
  its folder is created if missing. Results are unchanged for the shipped inputs.
- `check_kind` reports an analysis file meant for `main.py`, and errors exit with status 1 and a message.
"""
import argparse
import csv
import operator
from collections.abc import Callable, Sequence
from functools import reduce
from pathlib import Path

from src.capacity.common import SubCapacity, node_capacities
from src.capacity.protocols import SideswayMechanism
from src.capacity.results import FrameCapacity
from src.elements.frame_element import FrameElementFactory
from src.enums import Direction
from src.frame import build_regular_frame
from src.frame.regular_frame import RegularFrame
from src.io.files import (
    AnalysisFile,
    OutputPaths,
    export_to_json,
    load_analysis,
    load_building,
)
from src.io.mappers import (
    build_frame_sections,
    to_concrete,
    to_frame_geometry,
    to_materials,
    to_steel,
)
from src.io.schemas import (
    AnalysisKind,
    AnalysisOptions,
    BasicSectionCollectionInput,
    MultiFrameInput,
    Regular2DFrameInput,
    SimpleMaterialInput,
)
from src.io.schemas.analysis import PushDirection
from src.settings import MECHANISMS, AnalysisSettings
from src.subassembly import SubassemblyFactory
from src.subassembly.results import SubHierarchy

DIRECTIONS = {PushDirection.Positive: Direction.Positive, PushDirection.Negative: Direction.Negative}


def check_kind(analysis: AnalysisFile, expected: AnalysisKind, entry_point: str) -> None:
    """
    Checks that an analysis file is meant for the entry point that reads it

    Args:
        analysis (AnalysisFile): loaded analysis file
        expected (AnalysisKind): kind handled by the entry point
        entry_point (str): name of the entry point, for the error message

    Raises:
        ValueError: the `kind` of the file is another one
    """
    if analysis.kind is not expected:
        script = 'main.py' if analysis.kind is AnalysisKind.SingleFrame else 'main_multiframe.py'
        raise ValueError(f'the analysis has `kind: {analysis.kind.value}`: run it with {script}, '
                         f'not with {entry_point} (which needs `kind: {expected.value}`)')


def run(analysis_path: Path) -> dict:
    """
    Runs the analysis described by an analysis file and writes its results

    Args:
        analysis_path (Path): analysis YAML file with `kind: multiframe`

    Returns:
        dict: the results written to `output.results`

    Raises:
        FileNotFoundError: the analysis or the building file is missing
        ValueError: a file is not valid (`pydantic.ValidationError` included) or is not a building file
    """
    analysis = load_analysis(analysis_path)
    check_kind(analysis, AnalysisKind.MultiFrame, 'main_multiframe.py')
    return analyze(load_building(analysis.input), analysis.options, analysis.outputs)


def analyze(building: MultiFrameInput, options: AnalysisOptions, outputs: OutputPaths) -> dict:
    """
    Computes the capacity of the main and cross frames of a building and writes it to a JSON file

    Each frame curve is scaled by the number of identical frames, then the curves of the
    main frames are added together and so are those of the cross frames.

    Args:
        building (MultiFrameInput): validated building
        options (AnalysisOptions): analysis options
        outputs (OutputPaths): results file and optional folder of the subassembly CSV files

    Returns:
        dict: the results written to `outputs.results`
    """
    settings = AnalysisSettings.from_options(options)
    mechanism = MECHANISMS[options.mechanism]
    direction = DIRECTIONS[options.direction]

    def group_capacity(entries: list[tuple[Regular2DFrameInput, int]], prefix: str) -> FrameCapacity | None:
        """Sums the capacity of a group of frames, each scaled by its count"""
        curves = []
        for i, (frame, count) in enumerate(entries):
            capacity_curve = compute_capacity_curve(
                validated_sections=building.sections,
                validated_frame=frame,
                validated_materials=building.materials,
                mechanism=mechanism,
                settings=settings,
                direction=direction,
                sub_export_path=outputs.subassemblies / f'{prefix}_frame_{i}.csv' if outputs.subassemblies else None
            )
            curves.append(capacity_curve * count)
        return reduce(operator.add, curves) if curves else None

    main_capacity = group_capacity(building.frames.main_frames, 'main')
    cross_capacity = group_capacity(building.frames.cross_frames, 'cross')
    assert main_capacity is not None  # the schema requires at least one main frame

    results = {
        'tag': building.tag,
        'main_capacity': main_capacity.to_dict(),
        'cross_capacity': cross_capacity.to_dict() if cross_capacity is not None else None,
        'masses': building.masses
    }
    export_to_json(outputs.results, results)
    return results


def compute_capacity_curve(
        validated_sections: BasicSectionCollectionInput,
        validated_frame: Regular2DFrameInput,
        validated_materials: SimpleMaterialInput,
        mechanism: SideswayMechanism,
        settings: AnalysisSettings,
        direction: Direction = Direction.Positive,
        sub_export_path: Path | None = None
) -> FrameCapacity:
    """
    Builds the model of a frame and computes its capacity curve

    Args:
        validated_sections (BasicSectionCollectionInput): validated `sections`
        validated_frame (Regular2DFrameInput): validated frame description
        validated_materials (SimpleMaterialInput): validated `materials`
        mechanism (SideswayMechanism): mechanism that computes the capacity
        settings (AnalysisSettings): analysis strategies
        direction (Direction, optional): direction of push. Defaults to Direction.Positive.
        sub_export_path (Path, optional): CSV file where the subassembly capacities are written.
            Defaults to None (not written).

    Returns:
        FrameCapacity: capacity curve of the frame, displacement [m] and base shear [kN]
    """
    # Map validated input to domain objects
    concrete, steel = to_materials(validated_materials)       # by name (lists allowed)
    sections = build_frame_sections(validated_sections, concrete, steel, settings)

    # Build frame model
    frame = build_regular_frame(
        geometry=to_frame_geometry(validated_frame),
        sections=sections,
        element_factory=FrameElementFactory(settings.moment_rotation)
    )

    # Get subassemblies
    subassemly_factory = SubassemblyFactory(
        frame=frame,
        joint=settings.joint,
        base_joint=settings.base_joint,
        hierarchy=settings.hierarchy,
        stiffness=settings.stiffness,
        delta_axial=settings.delta_axial
    )

    # Compute capacity
    capacity_curve = mechanism(
        sub_factory=subassemly_factory,
        frame=frame,
        direction=direction
    )

    if sub_export_path is not None:
        export_subassemblies_as_csv(
            sub_export_path,
            subassemly_factory,
            frame,
            direction
        )

    return capacity_curve


def get_subassemby_hierarchy(sub_factory: SubassemblyFactory, frame: RegularFrame) -> dict[int, SubHierarchy]:
    """
    Gets the hierarchy of every beam-column subassembly

    Args:
        sub_factory (SubassemblyFactory): subassembly factory
        frame (RegularFrame): frame object

    Returns:
        dict[int, SubHierarchy]: hierarchy (critical element, capacity and rotations) by node id,
        base nodes excluded
    """
    return {
        sub_id: sub_factory.get_subassembly(sub_id).get_hierarchy()
        for sub_id in range(frame.verticals, frame.get_node_count())
    }


def export_subassemblies_as_csv(path: Path,
                                subassemly_factory: SubassemblyFactory,
                                frame: RegularFrame,
                                direction: Direction = Direction.Positive) -> None:
    """
    Writes the mixed sidesway capacity of every node of the frame to a CSV file

    Columns: node id `sub`, moment `M` [kNm], yielding `y` and ultimate `u` rotations [rad]
    and critical element `el`. Missing parent folders are created.

    Args:
        path (Path): CSV file
        subassemly_factory (SubassemblyFactory): subassembly factory of the frame
        frame (RegularFrame): frame object
        direction (Direction, optional): direction of push. Defaults to Direction.Positive.
    """
    subs = get_mixed_sidesway_capacities(subassemly_factory, frame, direction)
    header = ['sub', 'M', 'y', 'u', 'el']

    data = (
        (sub_id, sub.moment, sub.yielding, sub.ultimate, sub.element)
        for sub_id, sub in enumerate(subs)
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)

        writer.writerow(header)
        writer.writerows(data)


def get_mixed_sidesway_capacities(
        sub_factory: SubassemblyFactory,
        frame: RegularFrame,
        direction: Direction = Direction.Positive) -> list[SubCapacity]:
    """
    Gets the capacity of every node of the frame as used by the mixed sidesway

    Args:
        sub_factory (SubassemblyFactory): subassembly factory
        frame (RegularFrame): frame object
        direction (Direction, optional): Direction of push. Defaults to Direction.Positive.

    Returns:
        list[SubCapacity]: one entry per node id; base nodes report their column
        (`ElementType.Column`), the others their critical element
    """
    return node_capacities(sub_factory, frame, direction)


def cli(description: str, runner: Callable[[Path], dict], argv: Sequence[str] | None = None) -> int:
    """
    Command line shared by `main_multiframe.py` and `main.py`: one positional analysis file

    Args:
        description (str): help text of the command
        runner (Callable[[Path], dict]): function that runs the analysis file
        argv (Sequence[str], optional): arguments, `sys.argv[1:]` by default

    Returns:
        int: exit status, 0 on success; a missing or invalid file exits with status 1 and a message on stderr
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('analysis', type=Path, help='analysis YAML file (see examples/)')
    args = parser.parse_args(argv)
    try:
        runner(args.analysis)
    except (FileNotFoundError, ValueError) as error:
        parser.exit(1, f'error: {error}\n')
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Command line entry point: `python main_multiframe.py analysis.yaml`"""
    return cli('Capacity curves of the frames of a building.', run, argv)


if __name__ == '__main__':
    raise SystemExit(main())
