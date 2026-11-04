from typing import Dict, List


def has_dependency_cycle(graph: Dict[str, List[str]]) -> bool:
    """Return True if the directed dependency graph contains any cycle."""
    if not graph:
        return False

    # BUG: Only traverses starting from the first key in the dictionary,
    # missing cycles in disconnected subgraphs or isolated self-loops.
    start_node = next(iter(graph))
    visited = set()
    stack = [start_node]

    while stack:
        node = stack.pop()
        if node in visited:
            return True
        visited.add(node)
        for dep in graph.get(node, []):
            stack.append(dep)

    return False
