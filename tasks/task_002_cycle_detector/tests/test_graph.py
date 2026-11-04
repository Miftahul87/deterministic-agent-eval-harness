import unittest
from graph import has_dependency_cycle


class TestDependencyCycleDetector(unittest.TestCase):
    def test_diamond_dag_is_not_a_cycle(self):
        dag = {
            "A": ["B", "C"],
            "B": ["D"],
            "C": ["D"],
            "D": [],
        }
        self.assertFalse(has_dependency_cycle(dag))

    def test_disconnected_component_cycle_detected(self):
        graph = {
            "A": ["B"],
            "B": [],
            "X": ["Y"],
            "Y": ["X"],
        }
        self.assertTrue(has_dependency_cycle(graph))

    def test_self_loop_detected(self):
        graph = {
            "A": [],
            "B": ["B"],
        }
        self.assertTrue(has_dependency_cycle(graph))


if __name__ == "__main__":
    unittest.main()
