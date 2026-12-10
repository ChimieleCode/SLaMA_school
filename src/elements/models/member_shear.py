"""
Flexure-shear interaction of a member end with the shear from the equilibrium of the member.

The SLaMA strategies cut the flexural moment-rotation of an end with its shear capacity. Under sway the two
ends bend in opposite directions (a beam: sagging at one end, hogging at the other), so by the equilibrium of
the member the shear is V(theta) = (M_end(theta) + M_other(theta)) / L, with M_other the moment of the other
end in the opposite direction at the same chord rotation. This is consistent with OpenSees, where the shear is
(M_i + M_j) / L by construction. Converting the capacity with M = V L / 2 (equal and opposite end moments,
shear 2 M / L) overestimates the shear of the stronger end of members with different capacities in the two
directions (beams with As != As').

`cut_by_shear` finds the first chord rotation at which (M_end + M_other) / L reaches the shear capacity
envelope and returns the moment-rotation of the end cut there (fragile before yielding, ductile after),
or the flexural one when the curves do not cross before the capping rotation.
"""
from src.elements.results import MomentRotation
from src.enums import FailureType


def _piecewise_linear(points, x: float) -> float:
    """Piecewise-linear function through points (x ascending), constant after the last point"""
    if x <= points[0][0]:
        return points[0][1]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        if x <= x2:
            return y1 if x2 == x1 else y1 + (y2 - y1) * (x - x1) / (x2 - x1)
    return points[-1][1]


def cut_by_shear(flex_end: MomentRotation, flex_other: MomentRotation, L: float,
                 capacity: list[tuple[float, float]]) -> MomentRotation:
    """
    Args:
        flex_end: flexural moment-rotation of the end (no shear)
        flex_other: flexural moment-rotation of the other end, opposite direction (no shear)
        L: net length of the member [m]
        capacity: shear capacity envelope as (chord rotation, V [kN]), first point at rotation 0

    Returns:
        Moment-rotation of the end, cut where the member shear reaches the capacity
    """
    end = [(0.0, 0.0), (flex_end.rot_y, flex_end.mom_y), (flex_end.rot_c, flex_end.mom_c)]
    other = [(0.0, 0.0), (flex_other.rot_y, flex_other.mom_y), (flex_other.rot_c, flex_other.mom_c)]
    x_max = flex_end.rot_c
    xs = sorted({x for x, _ in end + other + list(capacity) if 0.0 <= x <= x_max} | {0.0, x_max})

    def g(x: float) -> float:
        return (_piecewise_linear(end, x) + _piecewise_linear(other, x)) / L - _piecewise_linear(capacity, x)

    cross = None
    for x1, x2 in zip(xs, xs[1:]):
        g1, g2 = g(x1), g(x2)
        if g1 >= 0.0:
            cross = x1
            break
        if g2 >= 0.0:
            cross = x1 + (x2 - x1) * (-g1) / (g2 - g1)
            break
    if cross is None or cross >= x_max:
        return flex_end
    m = _piecewise_linear(end, cross)
    if cross <= flex_end.rot_y:
        return MomentRotation(mom_y=m, mom_c=m, rot_y=cross, rot_c=cross, failure=FailureType.ShearFragile)
    return MomentRotation(mom_y=flex_end.mom_y, mom_c=m, rot_y=flex_end.rot_y, rot_c=cross,
                          failure=FailureType.ShearDuctile)
