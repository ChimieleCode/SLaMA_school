"""
Numerical helpers: root finding between two functions and intersection of two discretised curves.

`analytical_intersection` finds where two functions meet with Brent's method; `intersection` finds
the first crossing of two sampled curves by linear interpolation.

Changes from Michele's original implementation (commit 1a29efe):
- `import_from_json`, `export_to_json` and the configuration loader moved out (JSON helpers to
  `src/io/files.py`; the configuration file no longer exists); the module is purely numerical.
- `intersection` uses `np.interp` and a closed-form chord intersection instead of scipy `interp1d` and
  two 2x2 matrix inversions; same result up to float rounding. Curves without a common abscissa
  range raise `ValueError`, and it returns plain floats.
- Unused imports (`scipy`, `yaml`, `pyparsing`) removed; types use builtins; docstrings completed.
"""
from collections.abc import Callable, Sequence
from typing import Literal

import numpy as np
from scipy.optimize import root_scalar


def analytical_intersection(
    initial_guess: float,
    function_1: Callable[[float], float],
    function_2: Callable[[float], float],
    sign: Literal[1, -1, 0] = 0,
    bracket_size: float = 1e5) -> float:
    """
    Finds the intersection between two functions with Brent's method, starting from a guess

    Args:
        initial_guess: starting abscissa; the search bracket is built around it
        function_1: first function of the abscissa
        function_2: second function of the abscissa
        sign: search direction from the guess, 1 forward, -1 backward, 0 both ways
        bracket_size: half-width of the search bracket (full width, one-sided, if sign is +-1)

    Returns:
        Abscissa of the intersection

    Raises:
        ValueError: if the functions do not change order inside the bracket
            or the intersection has a negative ordinate
        RuntimeError: if the root finding does not converge
    """
    if sign in (-1, 1):
        start = initial_guess
        end = initial_guess + sign * bracket_size
        bracket = [min(start, end), max(start, end)]
    else:
        bracket = [initial_guess - bracket_size, initial_guess + bracket_size]

    def diff(x):
        return function_1(x) - function_2(x)

    result = root_scalar(diff, x0=initial_guess, bracket=bracket, method='brentq')

    if result.converged:
        x = result.root
        y = function_1(x)
        if y >= 0:
            return x
        else:
            raise ValueError('Intersection found but y < 0')
    else:
        raise RuntimeError('Root finding did not converge')


def intersection(x1: Sequence[float], y1: Sequence[float], x2: Sequence[float], y2: Sequence[float]) -> tuple[float, float] | None:
    """
    Finds the first intersection of two discretised curves

    Both curves are linearly interpolated on 50 evenly spaced abscissae over their common range;
    the first sign change of the difference is refined by intersecting the two chords there.
    The abscissae of each curve must be increasing.

    Args:
        x1: abscissae of the first curve
        y1: ordinates of the first curve
        x2: abscissae of the second curve
        y2: ordinates of the second curve

    Returns:
        (x, y) of the intersection, or None if the curves do not cross on their common range

    Raises:
        ValueError: if the abscissa ranges of the two curves do not overlap
    """
    start = max(x1[0], x2[0])
    stop = min(x1[-1], x2[-1])
    if start > stop:
        raise ValueError(f'Curves do not share an abscissa range: [{x1[0]}, {x1[-1]}] and [{x2[0]}, {x2[-1]}]')

    x_domain = np.linspace(start, stop)

    y1_interpolation = np.interp(x_domain, x1, y1)
    y2_interpolation = np.interp(x_domain, x2, y2)

    indexes = np.flatnonzero(np.diff(np.sign(y1_interpolation - y2_interpolation)))

    if indexes.size == 0:
        return None

    index = indexes[0]
    xa = x_domain[index]
    step = x_domain[index + 1] - xa
    slope_1 = (y1_interpolation[index + 1] - y1_interpolation[index]) / step
    slope_2 = (y2_interpolation[index + 1] - y2_interpolation[index]) / step

    # The difference changes sign on this chord, so the slopes differ
    x = xa + (y2_interpolation[index] - y1_interpolation[index]) / (slope_1 - slope_2)
    y = y1_interpolation[index] + slope_1 * (x - xa)

    return float(x), float(y)
