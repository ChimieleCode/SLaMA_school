"""
Capacity curve of a single frame, from an analysis file to a results JSON file.

Usage (from any folder):

    python main.py path/to/analysis.yaml

The analysis YAML (`kind: single_frame`) names the single-frame JSON file (see
`examples/single_frame/`), the output locations and, optionally, the analysis options (same as
`main_multiframe.py`).

The results JSON holds `name` (of the frame), `capacity` (name, effective mass [t] and curve of
(displacement [m], base shear [kN])) and `mass` (total mass of the floors of the frame [t]).
When `output.subassemblies` is set, `frame.csv` with the subassembly capacities is written there.
A short summary is printed.

Changes from Michele's original implementation (commit 1a29efe):
- Rewritten: the original was an exploratory script with hard-coded paths (`Inputs/Frame.json`,
  `Sections.json`, `Materials.json`, which do not exist) that could not even be imported.
  It computed several mechanisms (beam, column, mixed and damaged variants) and printed them.
- Now a command line tool like `main_multiframe.py`: one analysis YAML, validated `SingleFrameInput`,
  strategies injected from `AnalysisSettings`, one mechanism selected by `analysis.mechanism`.
- Reuses `compute_capacity_curve`, `check_kind` and `cli` of `main_multiframe.py`; the performance
  assessment (IS-V, IS-D, PAM) is no longer run here.
"""
from pathlib import Path

from main_multiframe import DIRECTIONS, check_kind, cli, compute_capacity_curve
from src.io.files import OutputPaths, export_to_json, load_analysis, load_single_frame
from src.io.schemas import AnalysisKind, AnalysisOptions, SingleFrameInput
from src.settings import MECHANISMS, AnalysisSettings


def run(analysis_path: Path) -> dict:
    """
    Runs the analysis described by an analysis file and writes its results

    Args:
        analysis_path (Path): analysis YAML file with `kind: single_frame`

    Returns:
        dict: the results written to `output.results`

    Raises:
        FileNotFoundError: the analysis or the frame file is missing
        ValueError: a file is not valid (`pydantic.ValidationError` included) or is a building file
    """
    analysis = load_analysis(analysis_path)
    check_kind(analysis, AnalysisKind.SingleFrame, 'main.py')
    return analyze(load_single_frame(analysis.input), analysis.options, analysis.outputs)


def analyze(frame: SingleFrameInput, options: AnalysisOptions, outputs: OutputPaths) -> dict:
    """
    Computes the capacity curve of a frame and writes it to a JSON file

    Args:
        frame (SingleFrameInput): validated frame with its materials and sections
        options (AnalysisOptions): analysis options
        outputs (OutputPaths): results file and optional folder of the subassembly CSV

    Returns:
        dict: the results written to `outputs.results`
    """
    capacity = compute_capacity_curve(
        validated_sections=frame.sections,
        validated_frame=frame,
        validated_materials=frame.materials,
        mechanism=MECHANISMS[options.mechanism],
        settings=AnalysisSettings.from_options(options),
        direction=DIRECTIONS[options.direction],
        sub_export_path=outputs.subassemblies / 'frame.csv' if outputs.subassemblies else None
    )
    results = {
        'name': frame.name,
        'capacity': capacity.to_dict(),
        'mass': sum(frame.m)
    }
    export_to_json(outputs.results, results)

    print(f'{frame.name}: {capacity.name}')
    print(f'  effective mass {capacity.mass:.1f} t, {len(capacity.disp)} curve points')
    print(f'  peak base shear {max(capacity.base_shear):.1f} kN, ultimate displacement {capacity.disp[-1]:.4f} m')
    print(f'  results: {outputs.results}')
    return results


def main(argv=None) -> int:
    """Command line entry point: `python main.py analysis.yaml`"""
    return cli('Capacity curve of a single frame.', run, argv)


if __name__ == '__main__':
    raise SystemExit(main())
