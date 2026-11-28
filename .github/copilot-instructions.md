# SLaMA_school Guidelines

Python framework for Seismic Lateral Mechanism Analysis (SLaMA) of 2D reinforced-concrete frames, following NTC2018. It computes capacity curves for beam, column, and mixed sidesway mechanisms, then performance metrics (ISV, ISD, PAM/EAL).

## Architecture

Main pipeline (batch entry point is [main_multiframe.py](../main_multiframe.py)):

1. **Input**: `Inputs/<tag>.json` is validated with pydantic in [model/validation/](../model/validation/). It holds `tag`, `materials`, `sections` (`columns`/`beams`), `frames` (`main_frames`/`cross_frames` as `[frame, count]` pairs), and `masses`.
2. **Materials and sections**: `Steel` and `Concrete` in [src/steel/](../src/steel/) and [src/concrete/](../src/concrete/). `BasicSectionCollectionBuilder` in [src/scripts/popolate_section_collection.py](../src/scripts/popolate_section_collection.py) builds `BasicSection` objects ([src/sections/basic_section.py](../src/sections/basic_section.py)).
3. **Frame**: `RegularFrameBuilder` produces a `RegularFrame` ([src/frame/regular_frame.py](../src/frame/regular_frame.py)), a graph of nodes. Node id = `floor * verticals + vertical`. Nodes `0..verticals-1` are base-level columns; higher ids are beam-column subassemblies.
4. **Subassemblies**: `SubassemblyFactory` ([src/subassembly.py](../src/subassembly.py)) wraps each node with its adjacent elements. It computes node type, joint capacity, and hierarchy (beam vs. column strength).
5. **Mechanisms**: functions in [src/capacity/](../src/capacity/) (`beam_sidesway`, `column_sidesway`, `mixed_sidesway`) take `sub_factory` and `frame` and return a `FrameCapacity` ([model/data_models/capacity.py](../model/data_models/capacity.py)). `FrameCapacity` supports `*` (count scaling) and `+` (summing frames).
6. **Output**: `export_to_json` writes `outputs/<tag>.json` with `main_capacity`, `cross_capacity`, and `masses`.
7. **Performance**: [src/performance/](../src/performance/) computes ISV/ISD, PAM, and risk class from a `SeismicHazard` ([src/hazard/](../src/hazard/)).

Configuration: [src/conf/config.yaml](../src/conf/config.yaml), parsed into `MNINTConfig` ([model/config.py](../model/config.py)). It is read at import time by `subassembly.py` and `basic_section.py` using a path relative to the repo root. Run scripts from the repo root.

A SOLID refactor (Protocols, strategies, value-keyed caching) is planned. Before changing `src/` read [instructions/solid-architecture.instructions.md](instructions/solid-architecture.instructions.md) and [instructions/refactor-roadmap.instructions.md](instructions/refactor-roadmap.instructions.md); full design in [docs/](../docs/README.md).

## Build and Run

- Install: `pip install -r requirements.txt` (a `.venv` also exists in the repo).
- Single tag: `python main_multiframe.py --input Inputs/2.json --output outputs/2.json [--subs DIR] [--mechanism mixed_sidesway|no_shear_sidesway|column_sidesway|beam_sidesway]`
- Tests: `.venv/bin/python -m unittest discover -s tests -t .` (about 3 s, run from the repo root with the venv). Layout and rules are in [.github/agents/slama-tester.agent.md](agents/slama-tester.agent.md).
- Refactoring contract: numerical results must match. `tests/support/golden/*.json` freezes current numbers and `tests/functional/pipeline` re-runs every `Inputs/*.json` against `outputs/*.json`. Regenerate golden data only for an intended numerical change: `.venv/bin/python -m tests.support.generate_golden`.
- Coverage (dev-only, not in `requirements.txt`): `.venv/bin/python -m coverage run --branch --source=src,model,main_multiframe -m unittest discover -s tests -t .` then `.venv/bin/python -m coverage report -m`.
- Lint: pre-commit (ruff, isort, autoflake, double-quote-string-fixer). Use single quotes, as the code does.

## Conventions and Gotchas

- Units appear to be SI with stresses in kPa: `fc: 25000` is C25 (25 MPa), lengths in m, areas in m², masses in kg. Confirm before changing units.
- `Direction` (`model/enums.py`) is `+1`/`-1`. Axial deltas for a node are non-zero only for external columns (vertical 0 and the last vertical).
- Config choices (`sub_hierarchy`, `sub_stiffness`, `shear_formulation`, `domain_mn`) are read from `config.yaml`. Do not hard-code them in algorithms.
- Use the existing pydantic models for input validation. Do not parse JSON ad hoc.
- `outputs/` and `*.ipynb` results are generated artifacts. Do not hand-edit them.

## Known Inconsistencies (ask before fixing)

- `Inputs/*.json` section entries use `id`, but `BasicSectionInput` ([model/validation/section_model.py](../model/validation/section_model.py)) requires `name`. Validation of the sample `Inputs/2.json` will fail as written.
- [run_batch.sh](../run_batch.sh) reads `inputs/` (lowercase; the folder is `Inputs/`), passes `--consider_shear` (not defined in `main_multiframe.py`), and calls `main_multiframe.py` with flags it does not accept.
- [main.py](../main.py) expects `Inputs/Frame.json`, `Inputs/Sections.json`, and `Inputs/Materials.json`. These are not present; older copies are in `old/` and `OLD_Inputs/`.
- [README.md](../README.md) has an outdated project tree, config snippet, and Python version (the code uses `X | None` and `list[...]`, which need Python 3.10+).
- `export_subassemblies_as_csv` works (the "does not work now" comment in `main_multiframe.py` is stale), but the CLI parses `--subs` and never passes it to `main()`.
- `ElementCollection` has `add_column`/`add_beam`, but `RegularFrameBuilder.build_frame` calls `add_column_element`/`add_beam_element`, so `main_multiframe.py` cannot build a frame as written. `model.validation` exports nothing, so `src.hazard`, `src.performance` and `main.py` fail to import. `src/plotting/capacity_curves.py` imports a missing `src.capacity.capacity`. The test suite shims these in `tests/support/compat.py`.
- `mixed_sidesway` raises for `Direction.Negative`. `get_low_stiffness`, `src/capacity/damaged_slama.py` and `src/capacity/mixed_sidesway_correctted.py` index dataclasses like dicts and fail. `compute_ISD` cannot use the 3-point curves the pipeline produces.
- The full list, each as an `expectedFailure` test, is in `tests/functional/test_known_defects.py`.
