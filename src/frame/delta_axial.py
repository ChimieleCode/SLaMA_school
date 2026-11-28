"""
Axial load variation induced by the overturning moment on external columns.

`gentile_delta_axial` gives, for a node, the variation of the column axial load [kN] per 1 kNm of column
moment following Gentile's PhD thesis (A.19-A.22): positive on the first vertical, negative on the last,
0 on internal ones.

Changes from Michele's original implementation (commit 1a29efe):
- New module: extracted from `RegularFrame.get_delta_axial` (src/frame/regular_frame.py) into a plain
  function implementing `DeltaAxialStrategy` (it is stateless, so no class); the formulas are unchanged.
- It reads the frame through `FrameLayout` (floors, verticals, `get_lengths()`), not private attributes.
- The unused `_delta_axial_ratios` / `delta_axial_ratios` helpers (old approach) are not carried over.
"""


from src.frame.protocols import FrameLayout


def gentile_delta_axial(
    frame: FrameLayout,
    node: int
) -> float:
    """
    Variation of the column axial load for a unit column moment, Gentile PhD thesis (A.19-A.22).

    Args:
        frame: frame layout (topology and dimensions).
        node: node id.

    Returns:
        Axial load variation [kN] per 1 kNm of column moment: positive on the first
        vertical, negative on the last one, 0 on internal verticals.
    """
    if frame.get_node_vertical(node) == 0:
        direction_multiplier = 1

    elif frame.get_node_vertical(node) == frame.verticals - 1:
        direction_multiplier = -1

    else:
        # internal node, no delta
        return 0

    floors = frame.floors

    # A.19 PhD Roberto Gentile
    shear_demand_ratio = (3 * frame.verticals - 2) / 2

    floor = frame.get_node_floor(node)
    # A.20 PhD Roberto Gentile
    lambda_1 = 2/((floors + 1) * floors) * (floors * (floors + 1) - floor * (floor - 1))/2
    lambda_2 = 1/((floors + 1) * floors) * (
        (floors * (floors + 1) * (2 * floors +1) - floor * (floor - 1) * (2 * floor - 1))/6
        - (floor - 1) * (floors * (floors + 1) - floor * (floor - 1))/2
    )
    # A.22 assuming l'c = H/2
    return direction_multiplier * 4 / frame.get_lengths()[-1] * lambda_2 / lambda_1 * shear_demand_ratio
