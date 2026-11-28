"""
Reading and writing of the analysis file (YAML), the structural data files and the results (JSON).

`load_analysis` returns an `AnalysisFile` with its paths resolved against the file folder;
`load_building` and `load_single_frame` return the validated structural data; `import_from_json`
and `export_to_json` read and write plain JSON dictionaries.

Changes from Michele's original implementation (commit 1a29efe):
- New module: `import_from_json` and `export_to_json` moved here from `src/utils.py`;
  `export_to_json` now creates the missing parent folders.
- Replaces the configuration loader of `src/utils.py` and the global YAML config file (`src/conf/`), read at
  import time: the options are the `analysis` block of a per-analysis YAML file, loaded by `load_analysis`.
- New loaders that validate with the pydantic schemas and report the path of a missing, malformed
  or wrong-kind file (`InputFileError`, `FileNotFoundError`, `ValueError`).
"""
import json
from dataclasses import dataclass
from pathlib import Path

import yaml

from src.io.schemas import (
    AnalysisFileInput,
    AnalysisKind,
    AnalysisOptions,
    MultiFrameInput,
    SingleFrameInput,
)


class InputFileError(ValueError):
    """An input file exists but its content has the wrong shape (e.g. a list instead of a mapping)."""


@dataclass(frozen=True)
class OutputPaths:
    """
    Resolved output locations of an analysis

    Attributes:
        results (Path): results JSON file
        subassemblies (Path, optional): folder of the subassembly CSV files, None to skip them
    """
    results: Path
    subassemblies: Path | None = None


@dataclass(frozen=True)
class AnalysisFile:
    """
    Content of an analysis file with its paths resolved against the folder of the file

    Attributes:
        kind (AnalysisKind): kind of structural data in `input`
        options (AnalysisOptions): analysis options
        input (Path): structural JSON file
        outputs (OutputPaths): output locations
    """
    kind: AnalysisKind
    options: AnalysisOptions
    input: Path
    outputs: OutputPaths


def import_from_json(filepath: Path) -> dict:
    """
    Imports a .json file and converts it into a dictionary

    Args:
        filepath (Path): path of the .json file

    Returns:
        dict: content of the file

    Raises:
        FileNotFoundError: the file does not exist
        json.JSONDecodeError: the file is not valid JSON
    """
    with open(filepath, 'r') as jsonfile:
        return json.loads(jsonfile.read())


def export_to_json(filepath: Path, data: dict) -> None:
    """
    Exports a given dict into a json file (UTF-8 characters kept, indented by 4 spaces);
    missing parent folders are created

    Args:
        filepath (Path): path of the .json file to write
        data (dict): JSON-serialisable content
    """
    filepath.parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, 'w') as jsonfile:
        json.dump(data, jsonfile, ensure_ascii=False, indent=4)


def _load_mapping(path: Path, loader) -> dict:
    """Reads a file with `loader` (json or yaml) and checks that its top level is a mapping"""
    if not path.is_file():
        raise FileNotFoundError(f'file not found: {path}')
    try:
        with open(path, 'r') as handle:
            content = loader(handle)
    except (json.JSONDecodeError, yaml.YAMLError) as error:
        raise ValueError(f'{path}: invalid syntax: {error}') from error
    if not isinstance(content, dict):
        raise InputFileError(f'{path}: the top level must be a mapping of keys')
    return content


def load_analysis(path: Path) -> AnalysisFile:
    """
    Reads and validates an analysis YAML file; its relative paths are resolved against its folder

    Args:
        path (Path): analysis YAML file

    Returns:
        AnalysisFile: kind of analysis, options, structural data file and output locations

    Raises:
        FileNotFoundError: the analysis file does not exist
        ValueError: invalid syntax, or (`pydantic.ValidationError`) unknown, missing or invalid keys
    """
    validated = AnalysisFileInput(**_load_mapping(path, yaml.safe_load))
    base = path.parent
    subassemblies = validated.output.subassemblies
    return AnalysisFile(
        kind=validated.kind,
        options=validated.analysis,
        input=base / validated.input,
        outputs=OutputPaths(
            results=base / validated.output.results,
            subassemblies=base / subassemblies if subassemblies is not None else None
        )
    )


def load_building(path: Path) -> MultiFrameInput:
    """
    Reads and validates a multi-frame building JSON file

    Args:
        path (Path): JSON file with `tag`, `materials`, `sections`, `frames` and `masses`

    Returns:
        MultiFrameInput: validated building

    Raises:
        FileNotFoundError: the file does not exist
        ValueError: the file is a single-frame file, or is not valid
    """
    content = _load_mapping(path, json.load)
    if 'frames' not in content:
        raise ValueError(f'{path} is not a building file (no `frames` key): analyse a single frame with main.py')
    return MultiFrameInput(**content)


def load_single_frame(path: Path) -> SingleFrameInput:
    """
    Reads and validates a single-frame JSON file

    Args:
        path (Path): JSON file with `materials`, `sections` and the frame data

    Returns:
        SingleFrameInput: validated frame

    Raises:
        FileNotFoundError: the file does not exist
        ValueError: the file is a building file, or is not valid
    """
    content = _load_mapping(path, json.load)
    if 'frames' in content:
        raise ValueError(f'{path} is a multi-frame building file: analyse it with main_multiframe.py')
    return SingleFrameInput(**content)
