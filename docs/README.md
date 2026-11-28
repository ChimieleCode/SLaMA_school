# SLaMA_school Documentation

| Document | Content |
|---|---|
| [architecture/current-state.md](architecture/current-state.md) | How `src/` is organised today and the SOLID issues found |
| [architecture/target-design.md](architecture/target-design.md) | Target Protocol interfaces and strategies for sections, elements, joints, subassemblies, frame and mechanisms |
| [architecture/caching.md](architecture/caching.md) | Value-keyed caching rules, overhead control and verification |
| [refactoring/roadmap.md](refactoring/roadmap.md) | Migration phases, verification per phase, open decisions |
| [adr/0001-protocols-over-abc.md](adr/0001-protocols-over-abc.md) | Decision: `typing.Protocol` instead of `ABC` |
| [adr/0002-value-keyed-caching.md](adr/0002-value-keyed-caching.md) | Decision: pure strategies, module-level caches keyed on frozen value objects |
| [adr/0003-composition-root.md](adr/0003-composition-root.md) | Decision: strategies selected once from config and injected |

Agent instructions that enforce these documents live in [../.github/instructions/](../.github/instructions/).
