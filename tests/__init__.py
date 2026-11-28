"""
unittest suite for SLaMA_school. Run from the repo root.

Added before the refactor as a regression net (commit 23d2015); changes since: it only applies
the compatibility shims of `tests.support.compat`, which are now an empty set.
"""
from tests.support import (  # noqa: F401  (applies shims before any test imports src)
    compat,
)
