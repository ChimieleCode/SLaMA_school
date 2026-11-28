"""
Factory that builds the subassembly of each frame node.

`SubassemblyFactory` collects the elements around a node of a frame, classifies the node
(`find_node_type`) and wraps everything in a `Subassembly`, injecting joint, hierarchy, stiffness and delta
axial strategies. Lengths are in m.

Changes from Michele's original implementation (commit 1a29efe):
- Moved from `SubassemblyFactory` in src/subassembly.py; `_find_nodetype` became the function
  `find_node_type`.
- Now a dataclass receiving the frame and the strategies (`joint`, `base_joint`, `hierarchy`, `stiffness`,
  `delta_axial`) instead of reading the config; the base node gets `base_joint`.
- The delta axial comes from a `DeltaAxialStrategy` instead of `RegularFrame.get_delta_axial`.
- `@cache` on `get_subassembly` (keyed on the factory identity, with name-mangled frame) is an explicit
  per-node dict; collection of elements by position is unchanged.
"""

from dataclasses import dataclass, field

from src.elements.protocols import ElementModel
from src.enums import NodeType
from src.frame.protocols import DeltaAxialStrategy, FrameModel
from src.joints.protocols import JointModel
from src.subassembly.protocols import HierarchyStrategy, StiffnessStrategy
from src.subassembly.subassembly import Subassembly


def find_node_type(below_column: ElementModel | None,
                   above_column: ElementModel | None,
                   left_beam: ElementModel | None,
                   right_beam: ElementModel | None) -> NodeType:
    """
    Classifies a node from the elements around it.

    Args:
        below_column, above_column, left_beam, right_beam: elements at the node, None if absent.

    Returns:
        Base if there is no column below; Top* if there is no column above;
        External/TopExternal if a beam is missing, Internal/TopInternal otherwise.
    """
    if below_column is None:
        return NodeType.Base
    elif above_column is None:
        if (left_beam is None) or (right_beam is None):
            return NodeType.TopExternal
        else:
            return NodeType.TopInternal
    elif (left_beam is None) or (right_beam is None):
        return NodeType.External
    else:
        return NodeType.Internal


@dataclass(eq=False)
class SubassemblyFactory:
    """
    Builds (once per node) the subassemblies of a frame, injecting the strategies.

    Args:
        frame: frame whose nodes are wrapped.
        joint: joint model of the beam-column nodes.
        base_joint: joint model of the nodes at the base.
        hierarchy: hierarchy strategy given to every subassembly.
        stiffness: stiffness strategy given to every subassembly.
        delta_axial: strategy computing the axial load variation of each node.
    """
    frame: FrameModel
    joint: JointModel
    base_joint: JointModel
    hierarchy: HierarchyStrategy
    stiffness: StiffnessStrategy
    delta_axial: DeltaAxialStrategy
    _subassemblies: dict[int, Subassembly] = field(init=False, default_factory=dict)

    def get_subassembly(self, node: int) -> Subassembly:
        """
        Returns the subassembly of a node, building it on first request.

        Args:
            node (int): node id

        Returns:
            Subassembly: subassembly object

        Raises:
            NodeNotFoundError: if the node does not exist.
            UnsupportedGeometryError: if the beams of an internal node have different depth.
        """
        if node not in self._subassemblies:
            self._subassemblies[node] = self._build(node)
        return self._subassemblies[node]

    def _build(self, node: int) -> Subassembly:
        """Collects the elements around a node and wraps them in a Subassembly."""
        frame = self.frame
        above_column = below_column = left_beam = right_beam = None
        beam_length = 0
        column_length = 0

        # Gets subassembly elements data
        for element in frame.get_node_elements(node):
            if element[1] == element[0] + frame.verticals:
                above_column = element[2]
                column_length += 0.5 * frame.get_interstorey_height(
                    frame.get_node_floor(node)
                )
                continue
            if element[1] == element[0] - frame.verticals:
                below_column = element[2]
                column_length += 0.5 * frame.get_interstorey_height(
                    frame.get_node_floor(node) - 1
                )
                continue
            if element[1] == element[0] - 1:
                left_beam = element[2]
                beam_length += 0.5 * frame.get_span_length(
                    frame.get_node_vertical(node) - 1
                )
                continue
            if element[1] == element[0] + 1:
                right_beam = element[2]
                beam_length += 0.5 * frame.get_span_length(
                    frame.get_node_vertical(node)
                )
                continue

        node_type = find_node_type(below_column, above_column, left_beam, right_beam)
        joint = self.base_joint if node_type is NodeType.Base else self.joint
        delta_axial = self.delta_axial(frame, node)

        return Subassembly(
            node=node,
            node_type=node_type,
            delta_axial=delta_axial,
            axial=frame.get_axial(node),
            beam_length=round(beam_length, 2),
            column_length=round(column_length, 2),
            upwind=delta_axial > 0,
            downwind=delta_axial < 0,
            joint=joint,
            hierarchy=self.hierarchy,
            stiffness=self.stiffness,
            left_beam=left_beam,
            right_beam=right_beam,
            below_column=below_column,
            above_column=above_column
        )
