"""
Undirected graph of frame nodes whose arches carry structural elements.

`Graph` holds nodes `0..node_count-1` and arches (an `ElementModel` each) visible from both ends;
`NodeNotFoundError` is raised for nodes, floors, verticals or spans outside the frame.

Changes from Michele's original implementation (commit 1a29efe):
- Typed with `ElementModel` instead of the `Element` ABC; converted to a dataclass with single-underscore
  attributes instead of name-mangled ones.
- `add_arch` stores the arch in both nodes (the builder used to add it twice, once per direction), checks
  `i_node < j_node` and ignores duplicates; the adjacency is a list per node (insertion order) instead of
  a set, so `get_node_elements` has a deterministic order.
- Bug fixed: `add_node` registered the new node under the wrong id (it incremented the count before
  creating the adjacency entry, leaving the new node without one and creating a spurious one).
- `NodeNotFoundError` accepts a message (it ignored the ones passed by the frame) and `__str__` returns it.
- `__repr__` and `get_node_elements` simplified; docstrings added.
"""

from dataclasses import dataclass, field

from src.elements.protocols import ElementModel


class NodeNotFoundError(Exception):
    """
    Raised when a node, floor, vertical or span is not part of the frame.

    Args:
        message: optional detail; defaults to a generic text.
    """
    message = 'given node was not found'

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)

    def __str__(self) -> str:
        return str(self.args[0])


@dataclass(repr=False, eq=False)
class Graph:
    """
    Graph data structure: nodes are the integers `0..node_count-1` and each arch
    holds an element, stored once but visible from both of its nodes.

    Args:
        node_count: number of nodes the graph starts with.
    """
    node_count: int
    _nodes: range = field(init=False)
    _adj_list: dict[int, list[tuple[int, ElementModel]]] = field(init=False)

    def __post_init__(self) -> None:
        self._nodes = range(self.node_count)
        self._adj_list = {node: [] for node in self._nodes}

    def get_nodes(self) -> range:
        """Returns the node ids, `range(node_count)`."""
        return self._nodes

    def get_node_count(self) -> int:
        """Returns the number of nodes."""
        return self.node_count

    def add_node(self) -> None:
        """Adds a node with no arches; its id is the previous node count."""
        self._adj_list[self.node_count] = []
        self.node_count += 1
        self._nodes = range(self.node_count)

    def add_arch(self, i_node: int, j_node: int, weight: ElementModel) -> None:
        """
        Adds an arch oriented from node i to node j, stored once and seen from both nodes.
        Adding the same arch again has no effect.

        Args:
            i_node: start node id (lower id).
            j_node: end node id (higher id).
            weight: element carried by the arch.

        Raises:
            ValueError: if `i_node >= j_node`.
            KeyError: if a node is not in the graph.
        """
        if i_node >= j_node:
            raise ValueError('arches are oriented from the lower to the higher node id')
        self._store(i_node, j_node, weight)
        self._store(j_node, i_node, weight)

    def _store(self, node: int, neighbour: int, weight: ElementModel) -> None:
        """Records the arch towards `neighbour` in the adjacency list of `node`, once."""
        arch = (neighbour, weight)
        if arch not in self._adj_list[node]:
            self._adj_list[node].append(arch)

    def does_node_exist(self, node: int) -> bool:
        """Returns True if `node` is defined in the graph."""
        return node in self._nodes

    def get_node_elements(self, node: int) -> list[tuple[int, int, ElementModel]]:
        """
        Returns the elements connected to a node.

        Args:
            node: node id.

        Returns:
            List of `(node, neighbour, element)` tuples, one per arch.

        Raises:
            NodeNotFoundError: if the node does not exist.
        """
        if node not in self._nodes:
            raise NodeNotFoundError
        return [(node, *neighbour) for neighbour in self._adj_list[node]]

    def __repr__(self) -> str:
        return ''.join(f'node {key} : {item} \n' for key, item in self._adj_list.items())
