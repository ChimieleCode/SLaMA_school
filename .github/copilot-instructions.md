# SLaMA_school Guidelines

Python framework for Seismic Lateral Mechanism Analysis (SLaMA) of 2D reinforced-concrete frames, following NTC2018. It computes capacity curves for beam, column, and mixed sidesway mechanisms, then performance metrics (ISV, ISD, PAM/EAL).

## Architecture

Main pipeline (entry points: [main_multiframe.py](../main_multiframe.py) for buildings and [main.py](../main.py) for a single frame; both take one analysis YAML and share their helpers):

1. **Input**: an analysis YAML (`kind`, `input`, `output`, optional `analysis` options) is read by [src/io/files.py](../src/io/files.py) (`load_analysis`), then the structural JSON it points to is validated with pydantic in [src/io/schemas/](../src/io/schemas/). Only `src/io/` may import pydantic and yaml. A multi-frame building file `Inputs/<tag>.json` holds `tag`, `materials`, `sections` (`columns`/`beams`, shared by the frames), `frames` (`main_frames`/`cross_frames` as `[frame, count]` pairs; `cross_frames` may be empty) and `masses`. A single-frame file holds `materials`, `sections` and `L`, `H`, `m`, `loads`, `columns`, `beams` (+ optional `name`). Examples: [examples/](../examples/); generate analysis files for existing JSONs with `tools/make_analysis_yaml.py`.
2. **Materials and sections**: `Steel` and `Concrete` (frozen value implementations of the `SteelModel`/`ConcreteModel` protocols) in [src/materials/](../src/materials/). Explicit mappers in [src/io/mappers.py](../src/io/mappers.py) turn validated input into domain objects (`Concrete`, `Steel`, `RCSectionData`, `FrameGeometry`, `NTC2018HazardParameters`), and `build_frame_sections` produces a frozen `FrameSections` (column and beam `RCSection` tuples, see [src/sections/rc_section.py](../src/sections/rc_section.py)). The domain never imports pydantic or `src.io`.
3. **Frame**: `build_regular_frame` takes a `FrameGeometry`, `FrameSections` and the injected `ElementFactory` and produces a `RegularFrame` ([src/frame/regular_frame.py](../src/frame/regular_frame.py)), a graph of nodes. Node id = `floor * verticals + vertical`. Nodes `0..verticals-1` are base-level columns; higher ids are beam-column subassemblies.
4. **Subassemblies**: `SubassemblyFactory` ([src/subassembly.py](../src/subassembly.py)) wraps each node with its adjacent elements. It computes node type, joint capacity, and hierarchy (beam vs. column strength).
5. **Mechanisms**: functions in [src/capacity/](../src/capacity/) (`beam_sidesway`, `column_sidesway`, `mixed_sidesway`) take `sub_factory` and `frame` and return a `FrameCapacity` ([src/capacity/results.py](../src/capacity/results.py)). `FrameCapacity` supports `*` (count scaling) and `+` (summing frames).
6. **Output**: `export_to_json` writes the results JSON named by `output.results` (`main_multiframe.py`: `tag`, `main_capacity`, `cross_capacity` (null without cross frames), `masses`; `main.py`: `name`, `capacity`, `mass`), plus optional subassembly CSVs (`output.subassemblies`).
7. **Performance**: [src/performance/](../src/performance/) computes ISV/ISD, PAM, and risk class from a `SeismicHazard` ([src/hazard/](../src/hazard/)).

Configuration: there is no global config file. Every option (mechanism, push direction, section and subassembly algorithms, joint parameters) lives in the `analysis` block of the analysis YAML, validated as `AnalysisOptions` ([src/io/schemas/analysis.py](../src/io/schemas/analysis.py), which also holds the option enums; every key optional, unknown keys are errors). The entry points resolve the options in the composition root: `AnalysisSettings.from_options` builds the strategies, `MECHANISMS[options.mechanism]` and the push direction are picked there. Paths in the YAML are relative to the YAML file, so scripts run from any folder.

Import boundary (enforced by `tests/functional/test_config_loading.py`): only `src/io/` imports `pydantic`; nothing outside `src/io/` imports `src.io`, except `src/settings.py`, which imports only `src.io.schemas.analysis` (the options schema and enums); only `src/io/files.py` reads files. Domain enums live in [src/enums.py](../src/enums.py).

A SOLID refactor (Protocols, strategies, value-keyed caching) is planned. Before changing `src/` read [instructions/solid-architecture.instructions.md](instructions/solid-architecture.instructions.md) and [instructions/refactor-roadmap.instructions.md](instructions/refactor-roadmap.instructions.md); full design in [docs/](../docs/README.md).

## Build and Run

- Install: `pip install -r requirements.txt` (a `.venv` also exists in the repo).
- Building: `python main_multiframe.py Inputs/analyses/2.yaml` (writes `outputs/2.json`). Single frame: `python main.py examples/single_frame/analysis.yaml`. The only argument is the analysis YAML; the mechanism (`mixed_sidesway|no_shear_sidesway|column_sidesway|beam_sidesway`), subassembly CSV folder and every other option are keys of the YAML (see [examples/multiframe/analysis.yaml](../examples/multiframe/analysis.yaml)). Programmatic: `main_multiframe.run(path)` / `main.run(path)`.
- Tests: `.venv/bin/python -m unittest discover -s tests -t .` (about 3 s, run from the repo root with the venv). Layout and rules are in [.github/agents/slama-tester.agent.md](agents/slama-tester.agent.md).
- Refactoring contract: numerical results must match. `tests/support/golden/*.json` freezes current numbers and `tests/functional/pipeline` re-runs every `Inputs/analyses/<tag>.yaml` against `outputs/*.json`. Regenerate golden data only for an intended numerical change: `.venv/bin/python -m tests.support.generate_golden`.
- Coverage (dev-only, not in `requirements.txt`): `.venv/bin/python -m coverage run --branch --source=src,main_multiframe -m unittest discover -s tests -t .` then `.venv/bin/python -m coverage report -m`.
- Lint: pre-commit (ruff, isort, autoflake, double-quote-string-fixer). Use single quotes, as the code does.

## Conventions and Gotchas

- Units appear to be SI with stresses in kPa: `fc: 25000` is C25 (25 MPa), lengths in m, areas in m², masses in t (base shear kN / (mass t × g) gives acceleration in g). Confirm before changing units.
- `Direction` (`src/enums.py`) is `+1`/`-1`. Axial deltas for a node are non-zero only for external columns (vertical 0 and the last vertical).
- Analysis choices (`analysis.sections`, `analysis.subassembly`, `analysis.joints`, mechanism, direction) come from the analysis YAML. Do not hard-code them in algorithms.
- Use the existing pydantic models for input validation. Do not parse JSON or YAML ad hoc.
- `Inputs/` and `outputs/` are gitignored (so is `Inputs/analyses/`).
- `outputs/` and `*.ipynb` results are generated artifacts. Do not hand-edit them.

## Known Inconsistencies (ask before fixing)

- [run_batch.sh](../run_batch.sh) reads `inputs/` (lowercase; the folder is `Inputs/`), passes `--consider_shear` (not defined in `main_multiframe.py`), and calls `main_multiframe.py` with flags it no longer accepts (the CLI takes only the analysis YAML).
- [README.md](../README.md) has an outdated project tree and Python version (the code uses `X | None` and `list[...]`, which need Python 3.10+).
- `compute_ISD` cannot use the 3-point curves the pipeline produces.
- The full list, each as an `expectedFailure` test, is in `tests/functional/test_known_defects.py`.
