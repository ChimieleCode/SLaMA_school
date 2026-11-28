"""
Compatibility shims so the suite runs against the current source.

Every shim is conditional: once the source defect is fixed the shim becomes a no-op and
its name never lands in APPLIED. The matching defects are tracked in
tests/functional/test_known_defects.py.

Added before the refactor as a regression net (commit 23d2015); changes since: the shims for the missing
validation exports, the `ElementCollection` method names, `id` keys and `src.capacity.capacity` were
removed as the defects were fixed, so `APPLIED` is empty; it still sets the working folder and backend.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Tests resolve repo files (Inputs/, outputs/, examples/) from the repo root.
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use('Agg')

# Names of the shims that were actually needed on this checkout.
APPLIED: set[str] = set()
