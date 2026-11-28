"""Compatibility shims so the suite runs against the current (partly inconsistent) source.

Every shim is conditional: once the source defect is fixed the shim becomes a no-op and
its name never lands in APPLIED. The matching defects are tracked in
tests/functional/test_known_defects.py.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# config.yaml is read at import time through a path relative to the repo root.
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use('Agg')

# Names of the shims that were actually needed on this checkout.
APPLIED: set[str] = set()

import importlib.util

# src/plotting/capacity_curves.py imports FrameCapacity from a module that no longer exists.
if importlib.util.find_spec('src.capacity.capacity') is None:
    import model.data_models.capacity as _capacity_model

    sys.modules['src.capacity.capacity'] = _capacity_model
    APPLIED.add('plotting_imports_missing_src_capacity_capacity')
