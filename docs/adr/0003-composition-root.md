# ADR 0003: Composition root for strategy selection

**Status**: accepted (planned)

## Context
`src/sections/basic_section.py` and `src/subassembly.py` read `config.yaml` at import time and pick algorithms with dict lookups inside domain classes. This couples the domain to the config file and to the working directory.

## Decision
`src/settings.py` defines a frozen `AnalysisSettings` with one field per strategy and `AnalysisSettings.from_config(cfg)`, which maps config enums to strategy instances through registry dicts. `main_multiframe.py` builds it once and injects it into builders and factories. Domain modules never read configuration.

## Consequences
- New algorithm = strategy class + enum value + registry entry; no consumer changes.
- Tests can inject strategies directly without editing `config.yaml`.
- Import-time side effects and the "run from repo root" requirement disappear from domain modules.
