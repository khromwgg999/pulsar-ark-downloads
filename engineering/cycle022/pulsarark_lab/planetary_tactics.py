"""Small deterministic path queries over public terrain and visible occupancy.

The planner never uses an unseen entity as a blocker. Actual movement remains
the Operation's responsibility and can discover an obstacle on a later tick.
No path, cache or controller state is added to persisted battle checkpoints.
"""
from collections import deque
from . import rts_rules, planetary_spatial, planetary_movement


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
