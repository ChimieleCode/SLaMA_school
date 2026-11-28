"""
Tests of the frame graph: nodes, arches and the elements seen from each node.

Added before the refactor as a regression net (commit 23d2015); changes since:
- An arch is now stored once and seen from both nodes, and must point to a higher node (`ValueError`).
"""
import unittest

from src.frame.graph import Graph, NodeNotFoundError


class GraphTests(unittest.TestCase):

    def setUp(self):
        self.graph = Graph(4)

    def test_nodes_are_a_range_of_the_given_size(self):
        self.assertEqual(list(self.graph.get_nodes()), [0, 1, 2, 3])
        self.assertEqual(self.graph.get_node_count(), 4)

    def test_does_node_exist(self):
        self.assertTrue(self.graph.does_node_exist(0))
        self.assertTrue(self.graph.does_node_exist(3))
        self.assertFalse(self.graph.does_node_exist(4))
        self.assertFalse(self.graph.does_node_exist(-1))

    def test_node_without_arches_has_no_elements(self):
        self.assertEqual(self.graph.get_node_elements(2), [])

    def test_arch_is_stored_once_and_seen_from_both_nodes(self):
        element = object()
        self.graph.add_arch(i_node=1, j_node=2, weight=element)
        self.assertEqual(self.graph.get_node_elements(1), [(1, 2, element)])
        self.assertEqual(self.graph.get_node_elements(2), [(2, 1, element)])

    def test_arch_must_point_to_a_higher_node(self):
        with self.assertRaises(ValueError):
            self.graph.add_arch(2, 1, object())
        with self.assertRaises(ValueError):
            self.graph.add_arch(1, 1, object())

    def test_node_with_several_arches_returns_all(self):
        a, b = object(), object()
        self.graph.add_arch(0, 1, a)
        self.graph.add_arch(0, 2, b)
        self.assertCountEqual(self.graph.get_node_elements(0), [(0, 1, a), (0, 2, b)])

    def test_same_arch_added_twice_is_stored_once(self):
        element = object()
        self.graph.add_arch(0, 1, element)
        self.graph.add_arch(0, 1, element)
        self.assertEqual(len(self.graph.get_node_elements(0)), 1)

    def test_unknown_node_raises(self):
        with self.assertRaises(NodeNotFoundError):
            self.graph.get_node_elements(10)

    def test_error_message(self):
        self.assertEqual(str(NodeNotFoundError()), 'given node was not found')

    def test_repr_lists_every_node(self):
        text = repr(self.graph)
        for node in range(4):
            self.assertIn(f'node {node} :', text)

    def test_empty_graph(self):
        empty = Graph(0)
        self.assertEqual(empty.get_node_count(), 0)
        self.assertFalse(empty.does_node_exist(0))

    def test_add_node_increases_count_and_range(self):
        self.graph.add_node()
        self.assertEqual(self.graph.get_node_count(), 5)
        self.assertTrue(self.graph.does_node_exist(4))


if __name__ == '__main__':
    unittest.main()
