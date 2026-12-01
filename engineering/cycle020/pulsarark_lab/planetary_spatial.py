"""Ruleset-5 building geometry, known-space paths and factory exits.

Entity positions are top-left anchors. Buildings block every footprint cell,
including during construction. Planning sees own and visible entities; actual
placement and the first movement step still check authoritative occupancy.
The exit guard prevents complete *local static* enclosure, not every possible
long-distance dead end. Mobile units may temporarily block a legal exit.
"""
from collections import deque
from types import MappingProxyType, SimpleNamespace

from . import rts_rules, planetary_layout

BUILDING_SIZES = MappingProxyType({
    'hq': (2, 2), 'generator': (1, 1), 'refinery': (2, 2), 'factory': (3, 2),
})
SERVICE_BUILDINGS = frozenset(('refinery', 'factory'))


def dimensions(op, kind):
    return BUILDING_SIZES.get(kind, (1, 1)) if op.ruleset >= rts_rules.SPATIAL_VERSION else (1, 1)


def footprint(op, kind, pos):
    width, height = dimensions(op, kind)
    x, y = pos
    return tuple((x + dx, y + dy) for dy in range(height) for dx in range(width))


def cells(op, entity):
    return footprint(op, entity.kind, entity.pos)


def perimeter(op, entity):
    occupied = set(cells(op, entity))
    return tuple(sorted({neighbor for pos in occupied for neighbor in op._neighbors(pos)
                         if op._inside(neighbor) and neighbor not in occupied}))


def _points(op, item):
    return cells(op, item) if hasattr(item, 'kind') else (item,)


def distance(op, a, b):
    return min(op._distance(p, q) for p in _points(op, a) for q in _points(op, b))


def known_occupied(op, side, exclude_id=None):
    visible = op.visible(side)
    return {pos for entity in op.entities.values()
            if entity.id != exclude_id and (entity.side == side or entity.id in visible)
            for pos in cells(op, entity)}


def buildable(op, side, kind, pos, *, known=False):
    """Pure geometry check; economic/technology/active checks stay in build().

    known=True is intended for an AI or preview planner. It must never inspect
    a hidden distant blocker to choose a placement. The authoritative build
    performs this check again against the actual footprint occupancy.
    """
    if kind not in BUILDING_SIZES or kind == 'hq' or not op._inside(pos):
        return False
    proposed = SimpleNamespace(kind=kind, pos=pos)
    proposed_cells = set(cells(op, proposed))
    if (any(not op._inside(p) for p in proposed_cells)
            or proposed_cells.intersection(op.blocked)
            or proposed_cells.intersection(op.deposits)
            or proposed_cells.intersection(planetary_layout.objective_cells(op))):
        return False
    visible = op.visible(side) if known else None
    entities = [e for e in op.entities.values()
                if not known or e.side == side or e.id in visible]
    occupied = {p for e in entities for p in cells(op, e)}
    if proposed_cells.intersection(occupied):
        return False
    if not any(e.side == side and e.kind in BUILDING_SIZES and e.ready <= op.tick
               and distance(op, e, proposed) <= 2 for e in entities):
        return False
    static = set(op.blocked) | set(op.deposits) | proposed_cells
    static.update(p for e in entities if e.kind in BUILDING_SIZES for p in cells(op, e))
    services = [e for e in entities if e.side == side and e.kind in SERVICE_BUILDINGS]
    if kind in SERVICE_BUILDINGS:
        services.append(proposed)
    return all(any(p not in static for p in perimeter(op, e)) for e in services)


def move_toward(op, unit, goal, reach=0, *, target_entity=None):
    """One shortest known-space step towards a point or observed footprint."""
    target = target_entity if target_entity is not None else goal
    def remaining(pos):
        return distance(op, pos, target)
    if remaining(unit.pos) <= reach:
        return
    occupied = known_occupied(op, unit.side, exclude_id=unit.id) | set(op.blocked)
    seen = {unit.pos}
    queue = deque([(unit.pos, None)])
    while queue:
        pos, first = queue.popleft()
        if remaining(pos) <= reach:
            if first is not None and op._free(first):
                unit.pos = first
            return
        for neighbor in sorted(op._neighbors(pos), key=remaining):
            if op._inside(neighbor) and neighbor not in occupied and neighbor not in seen:
                seen.add(neighbor)
                queue.append((neighbor, first if first is not None else neighbor))


def _known_static(op, side):
    """Stable known blockers; mobile traffic is not a permanent route wall."""
    visible = op.visible(side)
    return set(op.blocked) | {p for e in op.entities.values() if e.kind in BUILDING_SIZES
                             and (e.side == side or e.id in visible) for p in cells(op, e)}


def _rally_distances(op, factory, target):
    static = _known_static(op, factory.side)
    if target in static:
        return {}
    distances = {target: 0}
    queue = deque([target])
    while queue:
        pos = queue.popleft()
        for neighbor in op._neighbors(pos):
            if op._inside(neighbor) and neighbor not in static and neighbor not in distances:
                distances[neighbor] = distances[pos] + 1
                queue.append(neighbor)
    return distances


def factory_exit_cells(op, factory, *, known=False):
    """Open cardinal exits, and with rally only exits connected to that point.

    Rally routes use known static footprints. A temporarily occupied distant
    corridor does not erase a route, but the actual spawn cell must be free.
    No rally policy means local defence may still be produced without a path
    to the operation objective. Perimeter() returns unfiltered geometry.
    """
    occupied = (known_occupied(op, factory.side) if known else
                {p for e in op.entities.values() for p in cells(op, e)})
    exits = tuple(p for p in perimeter(op, factory)
                  if p not in op.blocked and p not in op.deposits and p not in occupied)
    target = op.rally_points.get(factory.id)
    if target is None:
        return exits
    distances = _rally_distances(op, factory, target)
    return tuple(sorted((p for p in exits if p in distances),
                        key=lambda p: (distances[p], planetary_layout.local_key(op,factory.side,p))
                        if op.ruleset>=rts_rules.TRAFFIC_VERSION else (distances[p],p)))


def factory_view(op, factory):
    exits = factory_exit_cells(op, factory, known=True)
    queue = op.queues.get(factory.id, ())
    return {'blocked_exit': bool(queue and queue[0][1] == 0 and not exits),
            'exit_cells': list(exits)}


def rally(op, factory, target):
    """Set a future-production policy after validating known geometry only."""
    if factory.kind != 'factory' or factory.ready > op.tick:
        raise ValueError('rally requires an owned completed factory')
    if target is None:
        op.rally_points.pop(factory.id, None)
        return
    if not op._inside(target) or target in op.blocked:
        raise ValueError('invalid rally destination')
    occupied = known_occupied(op, factory.side)
    if target in occupied:
        raise ValueError('invalid rally destination')
    # A temporary unit at an exit does not invalidate a factory policy; the
    # production phase will wait for an actual free exit. The route beyond it
    # is planned using known static geometry, without exposing hidden entities.
    distances = _rally_distances(op, factory, target)
    if any(p in distances and p not in op.deposits for p in perimeter(op, factory)):
        op.rally_points[factory.id] = target
        return
    raise ValueError('unreachable rally destination')
