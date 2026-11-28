"""
Generates analysis files (`analysis.yaml`) for existing structural JSON files

Usage (from the repository root):

    python tools/make_analysis_yaml.py Inputs/*.json [--kind multiframe|single_frame]
        [--out-dir Inputs/analyses] [--results-dir outputs]

For every `<name>.json` it writes `<out-dir>/<name>.yaml`, a minimal analysis file: `kind`,
`input: <path from out-dir to the JSON>` and `output.results: <path from out-dir to
results-dir>/<name>.json`. The analysis options are left out, so they keep their defaults. An
existing file is overwritten. See `examples/multiframe/analysis.yaml` for every option.

Changes from Michele's original implementation (commit 1a29efe):
- New module: `tools/` did not exist. It migrates the old `--input/--output` pairs of
  `main_multiframe.py` (and `run_batch.sh`) to the analysis files that the new entry points read.
"""
import argparse
import os
from collections.abc import Sequence
from pathlib import Path


def analysis_yaml(kind: str, input_path: str, results: str) -> str:
    """
    Writes the minimal analysis file

    Args:
        kind (str): `multiframe` or `single_frame`
        input_path (str): structural JSON file relative to the analysis file
        results (str): results file relative to the analysis file

    Returns:
        str: YAML text
    """
    return f'kind: {kind}\ninput: {input_path}\noutput:\n  results: {results}\n'


def make_analysis(json_path: Path, out_dir: Path, results_dir: Path, kind: str) -> Path:
    """
    Writes the analysis file of one structural JSON file

    Args:
        json_path (Path): structural JSON file
        out_dir (Path): folder that receives the analysis file
        results_dir (Path): folder of the results files
        kind (str): `multiframe` or `single_frame`

    Returns:
        Path: the written analysis file
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    input_path = Path(os.path.relpath(json_path, out_dir)).as_posix()
    results = Path(os.path.relpath(results_dir / json_path.name, out_dir)).as_posix()
    target = out_dir / f'{json_path.stem}.yaml'
    target.write_text(analysis_yaml(kind, input_path, results))
    return target


def main(argv: Sequence[str] | None = None) -> int:
    """Command line entry point, see the module docstring"""
    parser = argparse.ArgumentParser(description='Generate minimal analysis YAML files for structural JSON files.')
    parser.add_argument('files', nargs='+', type=Path, help='structural JSON files')
    parser.add_argument('--kind', choices=['multiframe', 'single_frame'], default='multiframe')
    parser.add_argument('--out-dir', type=Path, default=Path('Inputs/analyses'), help='folder of the analysis files')
    parser.add_argument('--results-dir', type=Path, default=Path('outputs'), help='folder of the results files')
    args = parser.parse_args(argv)
    for path in args.files:
        print(make_analysis(path, args.out_dir, args.results_dir, args.kind))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
