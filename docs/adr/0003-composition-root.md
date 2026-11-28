# ADR 0003: Composition root for strategy selection

**Status**: accepted (planned)

## Context
`src/sections/basic_section.py` and `src/subassembly.py` read `config.yaml` at import time and pick algorithms with dict lookups inside domain classes. This couples the domain to the config file and to the working directory.

## Decision
`src/settings.py` defines a frozen `AnalysisSettings` with one field per strategy and `AnalysisSettings.from_options(options)`, which maps config enums to strategies through registry dicts. `main_multiframe.py` builds it once and injects it into builders and factories. Domain modules never read configuration.

## Consequences
- New algorithm = strategy function (or frozen dataclass with parameters) + enum value + registry entry; no consumer changes.
- Tests can inject strategies directly without editing configuration files.
- Import-time side effects and the "run from repo root" requirement disappear from domain modules.

## Update (2026-11-28)
The global `config.yaml` and its `CONFIG_PATH` are removed. The options live in the `analysis` block of a per-analysis YAML (`AnalysisOptions` in `src/io/schemas/analysis.py`, unknown keys rejected, defaults equal to the former file), which also names the structural JSON and the outputs. `from_config(cfg)` became `from_options(options)`; the entry points (`main_multiframe.py`, `main.py`) also resolve the mechanism and push direction there. Paths are relative to the YAML file, so the "run from repo root" requirement is gone for the whole program.
