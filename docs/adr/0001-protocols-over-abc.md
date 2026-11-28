# ADR 0001: `typing.Protocol` instead of `ABC`

**Status**: accepted (planned)

## Context
`Section` and `Element` are `ABC` classes today. None of them carries shared behaviour; they only declare method signatures. Strategies should be lightweight frozen dataclasses or plain functions.

## Decision
All interfaces are `typing.Protocol`. Data attributes are declared as read-only `@property`, so frozen dataclass fields satisfy them. `@runtime_checkable` is added only where an `isinstance` check is needed. Code reuse is done by composition (e.g. hierarchy strategies sharing a core routine), not by base classes.

## Consequences
- Implementations need no inheritance and stay decoupled from interface modules.
- Conformance is checked statically by Pyright, not at instantiation.
- An `ABC` is reconsidered only if a template method with shared code becomes necessary.
