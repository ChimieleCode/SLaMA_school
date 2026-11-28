# Caching

The pipeline evaluates the same section, element and subassembly quantities many times (root finding in the hierarchy, repeated elements across floors, frames and input tags). Today's design avoids recomputation with value-keyed caches. The refactor must keep that and must not let caching dominate runtime.

## Rule

> Strategies are pure and cache-unaware. Caching sits once per quantity at the section/element facade, in module-level `functools.cache` helpers keyed only on hashable value objects. A stateless strategy is a module-level function, hashable by identity; a strategy with parameters is a frozen dataclass, hashable by value.

```python
@cache
def _moment_curvature(model: MomentCurvatureStrategy, data: RCSectionData, c: Concrete, s: Steel,
                      direction: Direction, axial: float) -> MomentCurvature:
    return model(data, c, s, direction, axial)

@dataclass(frozen=True)
class RCSection:
    ...
    def moment_curvature(self, direction: Direction, axial: float) -> MomentCurvature:
        return _moment_curvature(self.mc_model, self.data, self.concrete, self.steel,
                                 direction, round(axial, ndigits=2))
```

## Cached quantities and keys

| Quantity | Key |
|---|---|
| Moment-curvature | strategy, section data, concrete, steel, direction, `round(axial, 2)` |
| M-N domain | strategy, section data, concrete, steel, direction |
| Shear envelope | strategy, section data, concrete, steel, `round(L, 2)`, `round(axial, 2)` |
| Plastic hinge length | strategy, section data, steel, `round(L, 2)` |
| Moment-rotation | element (value), end, direction, `round(axial, 2)`, shear flag |
| Hierarchy / stiffness | strategy, subassembly (value), direction, shear flag |

## Requirements
- Strategy dataclasses, data, materials, sections, elements and subassemblies are `@dataclass(frozen=True)`, so equality and hashing are by value.
- Results are frozen because cached instances are shared.
- Keep the exact rounding of `axial` and `L`; golden results depend on it.
- No `@cache` on instance methods or properties: it is identity-keyed and keeps `self` alive. Use module-level caches or `functools.cached_property`.
- Elements are frozen value objects created by the `ElementFactory`; equal elements hash equal and hit the same cache entries (no element collection).

## Overhead control
- A frozen dataclass rebuilds a field tuple to hash on every call. A section key hashes data, two materials and four strategies.
- In the hottest path (M-N lookup inside `brentq`), cache only `MNDomain(section, direction)`; keep `np.interp` uncached as today.
- If profiling shows hashing is significant, precompute the hash once per object with `cached_property` (works on frozen dataclasses without `__slots__`). Do not add extra cache layers.
- Expose a `clear_caches()` helper for long batch runs.

## Verification
- Test: for a sample input, `cache_info().misses` equals the number of distinct (section, direction, axial) combinations used.
- Profile all `Inputs/*.json` before and after with `cProfile`; caching overhead should stay under about 10% of runtime, and total runtime should not increase.
