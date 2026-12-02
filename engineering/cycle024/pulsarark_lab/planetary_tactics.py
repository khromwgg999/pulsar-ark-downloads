"""Small deterministic path queries over public terrain and visible occupancy.

The planner never uses an unseen entity as a blocker. Actual movement remains
the Operation's responsibility and can discover an obstacle on a later tick.
No path, cache or controller state is added to persisted battle checkpoints.
"""
from collections import deque
from functools import lru_cache
from . import rts_rules, planetary_spatial, planetary_movement


@lru_cache(maxsize=4)
def _world_neighbors(size):
    """Immutable cardinal topology, shared by v10 queries of the same size.

    This cache contains coordinates only: no entities, visibility, terrain,
    orders or operation state. Every query rebuilds its own current blockers.
    Flat indices avoid four strict public-coordinate validations per BFS cell.
    """
    return tuple(tuple(neighbor for neighbor in (
        index + 1 if index % size < size - 1 else -1,
        index - 1 if index % size else -1,
        index + size if index < size * (size - 1) else -1,
        index - size if index >= size else -1,
    ) if neighbor >= 0) for index in range(size * size))


def _world_distances(size, source, blocked):
    values = [-1] * (size * size)
    for x, y in blocked:
        values[y * size + x] = -2
    origin = source[1] * size + source[0]
    values[origin] = 0
    queue = [origin]
    neighbors = _world_neighbors(size)
    # The growing list is a FIFO; each cell is enqueued once, including source.
    for current in queue:
        distance = values[current] + 1
        for neighbor in neighbors[current]:
            if values[neighbor] == -1:
                values[neighbor] = distance
                queue.append(neighbor)
    return {(index % size, index // size): values[index] for index in queue}


def visible_distances(op, unit, visible):
    """Shortest walking distance from one unit on the currently known grid."""
    blocked = set(op.blocked)
    if op.ruleset >= rts_rules.TRAFFIC_VERSION:
        blocked.update(planetary_movement.planning_occupied(op, unit, visible))
    elif op.ruleset >= rts_rules.SPATIAL_VERSION:
        blocked.update(pos for e in op.entities.values()
                       if (e.side == unit.side or e.id in visible) and e.id != unit.id
                       for pos in planetary_spatial.cells(op, e))
    else:
        blocked.update(e.pos for e in op.entities.values()
                       if e.id in visible and e.id != unit.id)
    if op.ruleset >= rts_rules.WORLD_VERSION:
        return _world_distances(op.size, unit.pos, blocked)
    distances = {unit.pos: 0}
    queue = deque([unit.pos])
    while queue:
        pos = queue.popleft()
        for neighbor in op._neighbors(pos):
            if (op._inside(neighbor) and neighbor not in blocked
                    and neighbor not in distances):
                distances[neighbor] = distances[pos] + 1
                queue.append(neighbor)
    return distances


def approach_distance(distances, target, reach=0):
    """Distance to a free cell within an action's ordinary Manhattan range."""
    x, y = target
    candidates = (distances[(x + dx, y + dy)]
                  for dx in range(-reach, reach + 1)
                  for dy in range(-reach + abs(dx), reach - abs(dx) + 1)
                  if (x + dx, y + dy) in distances)
    return min(candidates, default=None)
