"""
Regular 2D frame as a graph, and the function that builds it with its elements.

`RegularFrame` is a `Graph` with geometry (lengths, heights [m]), masses [t] and node loads [kN]; node id
= `floor * verticals + vertical`, floor 0 being the base level. `build_regular_frame` creates the beams
and columns with their clear lengths through an element factory and adds them as arches.

Changes from Michele's original implementation (commit 1a29efe):
- The frame is a dataclass; private `_lengths`, `_heights`, `_masses`, `_loads` are public fields
  (`lengths`, ...). The builder is the function `build_regular_frame(geometry, sections, element_factory)`
  (the build-then-get class `RegularFrameBuilder` was dropped); it takes `FrameGeometry`, `FrameSections` and
  an `ElementFactory` instead of `Regular2DFrameInput`, `SectionCollection`, an element class and an
  `ElementCollection`: elements are de-duplicated by value caching, so `get_elements` was removed.
- `get_delta_axial` (and the unused `_delta_axial_ratios`/`delta_axial_ratios`) moved to
  `delta_axial.py`; `floor_forces_distribution` and `forces_effective_height` are computed once in
  `__post_init__` instead of `@property @cache`.
- The builder's private helpers are module-level `_` functions (private methods name-mangled before) and
  `_column_length` computes the beam height once for all three cases.
- Bug fixed: `build_frame` called `add_column_element`/`add_beam_element`, which `ElementCollection`
  did not define; `build_regular_frame` now calls the element factory directly.
- `add_arch` is called once per element, the graph adds both directions.
- `NodeNotFoundError` messages say floor/vertical where the original said span; `get_effective_mass`
  builds the displacements in one `np.arange`; docstrings added.
"""

from dataclasses import dataclass, field
from math import floor

import numpy as np

from src.elements.protocols import ElementFactory, ElementModel
from src.frame.geometry import FrameGeometry
from src.frame.graph import Graph, NodeNotFoundError
from src.frame.sections import FrameSections


@dataclass(repr=False, eq=False)
class RegularFrame(Graph):
    """
    Regular 2D frame defined as a graph. Node id = `floor * verticals + vertical`;
    floor 0 is the base level.

    Args:
        node_count: number of nodes of the frame.
        lengths: x coordinates of the verticals starting from 0 [m].
        heights: z coordinates of the floors excluding the ground floor [m].
        masses: mass of each floor [t].
        loads: vertical load on each node, from tributary areas [kN].
    """
    lengths: list[float] = field(kw_only=True)
    heights: list[float] = field(kw_only=True)
    masses: list[float] = field(kw_only=True)
    loads: list[float] = field(kw_only=True)
    floor_forces_distribution: list[float] = field(init=False)
    """Fraction of the base shear applied at each floor, proportional to mass * height; sums to 1."""
    forces_effective_height: float = field(init=False)
    """Effective height of the floor force distribution [m]."""

    @property
    def spans(self) -> int:
        """Number of spans (bays)."""
        return len(self.lengths) - 1

    @property
    def verticals(self) -> int:
        """Number of verticals (column lines)."""
        return len(self.lengths)

    @property
    def floors(self) -> int:
        """Number of floors, excluding the base level."""
        return len(self.heights)

    def __post_init__(self) -> None:
        super().__post_init__()
        # NTC2018 §7.3.3.2: floor forces proportional to mass * height (plain sums are faster than
        # NumPy for a handful of floors and keep the historical floating-point results)
        force_height = sum(mass * height for mass, height in zip(self.masses, self.heights, strict=True))
        self.floor_forces_distribution = [
            (mass * height) / force_height for mass, height in zip(self.masses, self.heights, strict=True)
        ]
        self.forces_effective_height = sum(
            force * height for force, height in zip(self.floor_forces_distribution, self.heights, strict=True)
        )

    def get_node_id(self, floor: int, vertical: int) -> int:
        """
        Returns the node id at a floor and vertical.

        Args:
            floor: floor index, 0 is the base level.
            vertical: vertical index, 0 is the leftmost.

        Raises:
            NodeNotFoundError: if the floor or the vertical does not exist.
        """
        if floor > self.floors or floor < 0:
            raise NodeNotFoundError('Specified floor does not exist')
        if vertical > self.spans or vertical < 0:
            raise NodeNotFoundError('Specified vertical does not exist')
        return (floor * self.verticals) + vertical

    def get_node_floor(self, node: int) -> int:
        """
        Returns the floor of a node (0 is the base level).

        Raises:
            NodeNotFoundError: if the node does not exist.
        """
        if not self.does_node_exist(node):
            raise NodeNotFoundError('Given node does not exist')
        return floor(node / self.verticals)

    def get_node_vertical(self, node: int) -> int:
        """
        Returns the vertical of a node (0 is the leftmost).

        Raises:
            NodeNotFoundError: if the node does not exist.
        """
        if not self.does_node_exist(node):
            raise NodeNotFoundError('Given node does not exist')
        return node % self.verticals

    def get_node_position(self, node: int) -> tuple[int, int]:
        """
        Returns the `(vertical, floor)` position of a node.

        Raises:
            NodeNotFoundError: if the node does not exist.
        """
        if not self.does_node_exist(node):
            raise NodeNotFoundError('Given node does not exist')
        return self.get_node_vertical(node), self.get_node_floor(node)

    def get_node_coordinates(self, node: int) -> tuple[float, float]:
        """
        Returns the `(x, z)` coordinates of a node [m].

        Raises:
            NodeNotFoundError: if the node does not exist.
        """
        if not self.does_node_exist(node):
            raise NodeNotFoundError('Given node does not exist')
        vertical, floor = self.get_node_position(node)
        floor_heights = [0., *self.heights]
        return self.lengths[vertical], floor_heights[floor]

    def get_interstorey_height(self, floor: int) -> float:
        """
        Returns the interstorey height of a storey [m]; storey 0 spans from the
        ground to the first floor.

        Raises:
            NodeNotFoundError: if the floor does not exist.
        """
        if floor > self.floors or floor < 0:
            raise NodeNotFoundError('Specified floor does not exist')
        if floor == 0:
            return self.heights[0]
        return self.heights[floor] - self.heights[floor - 1]

    def get_span_length(self, span: int) -> float:
        """
        Returns the centre-to-centre length of a span, numbered from 0 [m].

        Raises:
            NodeNotFoundError: if the span does not exist.
        """
        if span >= self.spans or span < 0:
            raise NodeNotFoundError('Specified span does not exist')
        return self.lengths[span + 1] - self.lengths[span]

    def get_axial(self, node: int) -> float:
        """
        Returns the total axial force on a node, summing the loads of its vertical
        from the node up to the roof [kN], rounded to 2 decimals.
        """
        return round(sum(self.loads[node::self.verticals]), ndigits=2)

    def get_floor_height(self, floor: int) -> float:
        """
        Returns the absolute height of a floor above the ground [m].

        Raises:
            NodeNotFoundError: if the floor is the base level or does not exist.
        """
        if floor <= 0 or floor > self.floors:
            raise NodeNotFoundError('Specified floor does not exist')
        return self.heights[floor - 1]

    def get_heights(self) -> list[float]:
        """Returns the absolute height of every floor, excluding the ground [m]."""
        return self.heights

    def get_lengths(self) -> list[float]:
        """Returns the x coordinate of every vertical, starting from 0 [m]."""
        return self.lengths

    def get_effective_mass(self) -> float:
        """
        Returns the effective mass of the first mode assuming a linear mode shape [t].
        """
        disp = np.arange(1, self.floors + 1)
        masses = np.asarray(self.masses)
        mass_disp = np.dot(masses, disp)
        mass_disp_sq = np.dot(masses, disp**2)
        return mass_disp**2 / mass_disp_sq

    def __str__(self) -> str:
        return f"""
        Regular2DFrame Object
        verticals   : {self.verticals}
        floors      : {self.floors}
        L           : {self.lengths}
        H           : {self.heights}
        m           : {self.masses}
        loads       : {self.loads}
        sections    : .elements
        graph       : use repr()
        """


def build_regular_frame(
    geometry: FrameGeometry,
    sections: FrameSections,
    element_factory: ElementFactory
) -> RegularFrame:
    """
    Builds a `RegularFrame` from the frame geometry and the sections: beams and
    columns are created through the element factory with their clear lengths.

    Args:
        geometry: normalised frame description.
        sections: sections indexed by the tags in `geometry`.
        element_factory: creates an element from a section and a length.

    Returns:
        The frame with the beams and columns of every floor added to its graph.
    """
    frame = RegularFrame(len(geometry.loads),
                         lengths=[*geometry.L],
                         heights=[*geometry.H],
                         masses=[*geometry.m],
                         loads=[*geometry.loads])
    for storey in range(len(geometry.H)):
        _add_storey_beams(frame, geometry, sections, element_factory, storey)
        _add_storey_columns(frame, geometry, sections, element_factory, storey)
    return frame


def _add_storey_columns(frame: RegularFrame, geometry: FrameGeometry, sections: FrameSections,
                        element_factory: ElementFactory, floor: int) -> None:
    """Adds the columns of a storey, from its base nodes to the nodes above."""
    for vertical in range(frame.verticals):
        node = vertical + (floor * frame.verticals)
        column_data = _column_length(frame, geometry, sections, floor, vertical)
        element = element_factory(
            sections.columns[column_data['tag']],
            column_data['length']
        )
        _add_element(frame, node, node + frame.verticals, element)


def _add_storey_beams(frame: RegularFrame, geometry: FrameGeometry, sections: FrameSections,
                      element_factory: ElementFactory, floor: int) -> None:
    """Adds the beams of the level at the top of a storey."""
    for span in range(frame.spans):
        node = span + ((floor + 1) * frame.verticals)
        beam_data = _beam_length(geometry, sections, floor, span)
        element = element_factory(
            sections.beams[beam_data['tag']],
            beam_data['length']
        )
        _add_element(frame, node, node + 1, element)


def _column_length(frame: RegularFrame, geometry: FrameGeometry, sections: FrameSections,
                   floor: int, vertical: int) -> dict:
    """
    Returns the section tag and clear length [m] of a column: storey height minus
    the deepest beam framing into its top node.
    """
    data = geometry
    if floor == 0:
        storey_height = data.H[0]
    else:
        storey_height = data.H[floor] - data.H[floor - 1]

    if vertical == 0:
        beam_height = sections.beams[data.beams[floor][0]].height
    elif vertical == frame.spans:
        beam_height = sections.beams[data.beams[floor][-1]].height
    else:
        beam_height = max(
            sections.beams[data.beams[floor][vertical]].height,
            sections.beams[data.beams[floor][vertical - 1]].height
        )
    return {
        'tag': data.columns[floor][vertical],
        'length': storey_height - beam_height
    }


def _beam_length(geometry: FrameGeometry, sections: FrameSections, floor: int, span: int) -> dict:
    """
    Returns the section tag and clear length [m] of a beam: span length minus
    half the height of the columns at both ends.
    """
    data = geometry
    span_length = data.L[span + 1] - data.L[span]
    column_1 = sections.columns[data.columns[floor][span]]
    column_2 = sections.columns[data.columns[floor][span + 1]]
    return {
        'tag': data.beams[floor][span],
        'length': span_length - 0.5 * (column_1.height + column_2.height)
    }


def _add_element(frame: RegularFrame, node1: int, node2: int, element: ElementModel) -> None:
    """Adds an element as an arch between two nodes."""
    frame.add_arch(i_node=node1, j_node=node2, weight=element)
