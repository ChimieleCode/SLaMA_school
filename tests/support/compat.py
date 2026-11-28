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

import model.validation as _validation
from model.validation import hazard_input as _hazard_input

# src.hazard imports NTC2018HazardInput from the (export-less) model.validation package.
if not hasattr(_validation, 'NTC2018HazardInput'):
    _validation.NTC2018HazardInput = _hazard_input.NTC2018HazardInput
    APPLIED.add('validation_package_does_not_export_hazard_input')

from src.collections.element_collection import ElementCollection

# RegularFrameBuilder calls add_*_element, the collection only defines add_*.
if not hasattr(ElementCollection, 'add_column_element'):
    ElementCollection.add_column_element = ElementCollection.add_column
    APPLIED.add('element_collection_api_mismatch')
if not hasattr(ElementCollection, 'add_beam_element'):
    ElementCollection.add_beam_element = ElementCollection.add_beam
    APPLIED.add('element_collection_api_mismatch')

import importlib.util

# src/plotting/capacity_curves.py imports FrameCapacity from a module that no longer exists.
if importlib.util.find_spec('src.capacity.capacity') is None:
    import model.data_models.capacity as _capacity_model

    sys.modules['src.capacity.capacity'] = _capacity_model
    APPLIED.add('plotting_imports_missing_src_capacity_capacity')
