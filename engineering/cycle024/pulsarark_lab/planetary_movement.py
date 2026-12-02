"""Ruleset-6 simultaneous cardinal movement on a post-combat snapshot.

Only movement intentions are collected during the unit phase. Cargo actions
still consume that unit's action, and every accepted displacement is committed
together afterwards. Friendly followers may enter cells being vacated through
an acyclic chain ending in a free cell. Enemy occupancy and crossing swaps are
never passable. A moving friendly head-on pair can use one free side cell;
stationary orders and service jobs are never pushed out of the way.
"""
from collections import deque
from dataclasses import dataclass, field

from . import planetary_spatial as spatial

MAX_WAIT = 255
MOVING_ORDERS = frozenset(('move', 'attack_move', 'investigate', 'attack', 'harvest', 'return'))


@dataclass
class _Intent:
    source: tuple
    destination: tuple
    distances: dict


@dataclass
class _Phase:
    positions: dict
    occupants: dict
    blockers: dict
    eligible: frozenset
    scope: frozenset
    attempts: set = field(default_factory=set)
    intents: dict = field(default_factory=dict)


def _potential_mover(op, unit, visible):
    """Owned intent may be consulted; no foreign order is inspected."""
    from .planetary_operations import UNITS
    if unit.kind not in UNITS or not unit.order or unit.ready > op.tick:
        return False
    kind, target = unit.order
    if kind in ('move', 'attack_move', 'investigate'):
        return unit.pos != target
    if kind == 'attack':
        enemy = op.entities.get(target)
        return (enemy is not None and enemy.id in visible
                and spatial.distance(op, unit, enemy) > op.unit_values(unit.side,unit.kind)[2])
    if kind not in ('harvest', 'return') or unit.kind != 'harvester':
        return False
    from .refinery_service import returning
    if returning(op, unit):
        receivers = [e for e in op.entities.values() if e.side == unit.side
                     and e.kind == 'refinery' and e.ready <= op.tick and e.hp > 0]
        if not receivers:
            return False
        refinery = op.entities.get(unit.delivery_target)
        if (refinery is not None and refinery.side == unit.side
                and refinery.kind == 'refinery' and refinery.ready <= op.tick):
            return spatial.distance(op, unit, refinery) != 1
        # With no retained receiver, an adjacent completed own receiver is
        # chosen before movement. Unloading/queue/power waiting stays solid.
        return not any(spatial.distance(op, unit, e) == 1 for e in receivers)
    return kind == 'harvest' and op.deposits.get(target, 0) > 0 and op._distance(unit.pos, target) > 1


def _known_blockers(op, side, visible, eligible=None):
    result = set(op.blocked)
    for entity in op.entities.values():
        if entity.side != side and entity.id not in visible:
            continue
        moving_friend = (entity.side == side
                         and (eligible is None or entity.id in eligible)
                         and _potential_mover(op, entity, visible))
        if not moving_friend:
            result.update(spatial.cells(op, entity))
    return result


def planning_occupied(op, unit, visible=None):
    """Known walls, visible enemies and stationary friends for v6 routes.

    A potentially moving ally is a dependency, not a permanent route wall.
    Actual movement can still wait when that ally does not vacate this tick.
    The post-combat phase freezes these facts before any cargo action runs.
    """
    phase = getattr(op, '_traffic_phase', None)
    if phase is not None:
        blocked = set(phase.blockers[unit.side])
    else:
        visible = op.visible(unit.side) if visible is None else visible
        blocked = _known_blockers(op, unit.side, visible)
    blocked.difference_update(spatial.cells(op, unit))
    return blocked


def begin(op, eligible_ids, *, _single=False):
    """Start after shooting/deaths, before refinery preparation or cargo."""
    from .planetary_operations import SIDES, UNITS
    if getattr(op, '_traffic_phase', None) is not None:
        raise RuntimeError('movement phase already active')
    cleanup(op)
    eligible = frozenset(uid for uid in eligible_ids if uid in op.entities)
    positions = {uid: entity.pos for uid, entity in op.entities.items()}
    occupants = {cell: entity.id for entity in op.entities.values()
                 for cell in spatial.cells(op, entity)}
    visibility = {side: op.visible(side) for side in SIDES}
    blockers = {side: _known_blockers(op, side, visibility[side], eligible)
                for side in SIDES}
    scope = (eligible if _single else
             frozenset(e.id for e in op.entities.values() if e.kind in UNITS))
    op._traffic_phase = _Phase(positions, occupants, blockers, eligible, scope)


def _rotating_key(op, position):
    # No entity ID, creation order or side spelling enters arbitration. This
    # coordinate cursor rotates; it is not a guarantee of rotation equivariance
    # or of progress through physically impossible opposing traffic.
    from .planetary_layout import turn_key
    return turn_key(op, position)


def _priority(op, uid, phase):
    return (-op.traffic_wait.get(uid, 0), _rotating_key(op, phase.positions[uid]))


def _walk_distances(op, goals, blocked):
    distances = {cell: 0 for cell in goals}
    queue = deque(goals)
    while queue:
        position = queue.popleft()
        for neighbor in op._neighbors(position):
            if op._inside(neighbor) and neighbor not in blocked and neighbor not in distances:
                distances[neighbor] = distances[position] + 1
                queue.append(neighbor)
    return distances


def _distances(op, unit, goal, reach, target_entity):
    target_cells = spatial.cells(op, target_entity) if target_entity is not None else (goal,)
    blocked = planning_occupied(op, unit)
    goals = {cell for point in target_cells
             for dx in range(-reach, reach + 1)
             for dy in range(-reach + abs(dx), reach - abs(dx) + 1)
             for cell in ((point[0] + dx, point[1] + dy),)
             if op._inside(cell) and cell not in blocked}
    return _walk_distances(op, goals, blocked)


def move_toward(op, unit, goal, reach=0, *, target_entity=None):
    """Collect one ordinary path step, or run one isolated private step."""
    standalone = getattr(op, '_traffic_phase', None) is None
    if standalone:
        begin(op, (unit.id,), _single=True)
    try:
        phase = op._traffic_phase
        if unit.id not in phase.eligible:
            raise RuntimeError('unit not eligible for movement phase')
        if unit.id in phase.attempts:
            raise RuntimeError('unit attempted multiple moves in one phase')
        target = target_entity if target_entity is not None else goal
        if spatial.distance(op, unit, target) <= reach:
            return
        phase.attempts.add(unit.id)
        distances = _distances(op, unit, goal, reach, target_entity)
        candidates = [cell for cell in op._neighbors(unit.pos) if cell in distances]
        if not candidates:
            return
        from .planetary_layout import local_key
        destination = min(candidates, key=lambda cell: (distances[cell], local_key(op, unit.side, cell)))
        phase.intents[unit.id] = _Intent(unit.pos, destination, distances)
    finally:
        if standalone:
            resolve(op)


def _replan_stationary_allies(op, phase):
    """A would-be mover with no actual intent is a known stationary ally.

    A failed Move into a building, missing receiver or unusable route must
    not trap otherwise mobile followers on an open field. Only own facts are
    added to that side's route map; enemy intentions are never consulted.
    Blockers only grow and intents can only disappear, so this reaches a
    fixed point within at most the snapshot entity count plus one passes.
    """
    from .planetary_operations import UNITS, SIDES
    from .planetary_layout import local_key
    for _ in range(len(phase.positions) + 1):
        additions = {side: set() for side in SIDES}
        for unit in op.entities.values():
            if unit.kind in UNITS and unit.id in phase.positions and unit.id not in phase.intents:
                additions[unit.side].add(phase.positions[unit.id])
        additions = {side: positions - phase.blockers[side] for side, positions in additions.items()}
        if not any(additions.values()):
            return
        for side, positions in additions.items():
            phase.blockers[side].update(positions)
        for uid, intent in list(phase.intents.items()):
            unit = op.entities[uid]
            blocked = planning_occupied(op, unit)
            goals = {cell for cell, distance in intent.distances.items()
                     if distance == 0 and cell not in blocked}
            distances = _walk_distances(op, goals, blocked)
            candidates = [cell for cell in op._neighbors(intent.source) if cell in distances]
            if not candidates:
                del phase.intents[uid]
                continue
            intent.distances = distances
            intent.destination = min(candidates, key=lambda cell: (distances[cell], local_key(op, unit.side, cell)))


def _head_on_yields(op, phase):
    """One local sidestep for a moving allied pair, never an edge swap."""
    visited = set()
    for uid in sorted(phase.intents, key=lambda key: _priority(op, key, phase)):
        intent = phase.intents[uid]
        other_id = phase.occupants.get(intent.destination)
        other = phase.intents.get(other_id)
        if (other is None or other.destination != intent.source
                or op.entities[uid].side != op.entities[other_id].side
                or uid in visited or other_id in visited):
            continue
        visited.update((uid, other_id))
        yielding = max((uid, other_id), key=lambda key: _priority(op, key, phase))
        step = phase.intents[yielding]
        x, y = step.source
        candidates = ((x, y - 1), (x, y + 1)) if step.destination[0] != x else ((x - 1, y), (x + 1, y))
        # These are actual candidate first steps, so physical collision checks
        # are authoritative. No distant hidden occupancy affects route choice.
        candidates = [cell for cell in candidates if cell in step.distances
                      and cell not in phase.occupants and cell not in op.blocked]
        if candidates:
            step.destination = min(candidates, key=lambda cell: (step.distances[cell], _rotating_key(op, cell)))


def resolve(op):
    """Commit collision-free friendly chains together and age real waits."""
    phase = getattr(op, '_traffic_phase', None)
    if phase is None:
        return
    try:
        _replan_stationary_allies(op, phase)
        _head_on_yields(op, phase)
        contenders = {}
        for uid, intent in phase.intents.items():
            if (uid in op.entities and op.entities[uid].pos == intent.source
                    and op._inside(intent.destination) and intent.destination not in op.blocked
                    and op._distance(intent.source, intent.destination) == 1):
                contenders.setdefault(intent.destination, []).append(uid)
        selected = {min(ids, key=lambda uid: _priority(op, uid, phase)) for ids in contenders.values()}
        memo = {}
        visiting = set()

        def permitted(uid):
            if uid in memo:
                return memo[uid]
            if uid in visiting:
                return False
            visiting.add(uid)
            occupant = phase.occupants.get(phase.intents[uid].destination)
            allowed = occupant is None
            if occupant is not None:
                allowed = (occupant in selected and occupant in op.entities
                           and op.entities[occupant].side == op.entities[uid].side
                           and permitted(occupant))
            visiting.remove(uid)
            memo[uid] = allowed
            return allowed

        moved = {uid for uid in selected if permitted(uid)}
        for uid in moved:
            op.entities[uid].pos = phase.intents[uid].destination
        for uid in phase.scope:
            if uid in phase.attempts and uid not in moved and uid in op.entities:
                # The private direct-call helper may be used at tick zero;
                # no persisted age can exceed the operation's elapsed ticks.
                age = min(MAX_WAIT, op.tick, op.traffic_wait.get(uid, 0) + 1)
                if age:
                    op.traffic_wait[uid] = age
            else:
                op.traffic_wait.pop(uid, None)
        for uid in moved:
            unit = op.entities[uid]
            if unit.order and unit.order[0] in ('move', 'attack_move', 'investigate') and unit.pos == unit.order[1]:
                unit.order = ('hold', unit.pos) if unit.order[0] in ('attack_move','investigate') else None
                if unit.kind == 'harvester':
                    unit.cargo_state = 'idle'
    finally:
        del op._traffic_phase


def cancel(op, uid):
    """A successfully accepted new intent starts with no inherited priority."""
    op.traffic_wait.pop(uid, None)


def cleanup(op):
    from .planetary_operations import UNITS
    for uid in list(op.traffic_wait):
        unit = op.entities.get(uid)
        if (unit is None or unit.kind not in UNITS or not unit.order
                or unit.order[0] not in MOVING_ORDERS):
            op.traffic_wait.pop(uid)


def view(op, unit):
    """Owner-only telemetry, without a blocker ID, route or hidden reason."""
    age = op.traffic_wait.get(unit.id, 0)
    return {'waiting_ticks': age, 'waiting': bool(age)}


def validate_saved(op, data):
    """Strict, pure restoration; unknown/stationary entries are not repaired."""
    from .planetary_operations import UNITS
    if not isinstance(data, dict):
        raise ValueError('invalid saved traffic waits')
    restored = {}
    for uid, age in data.items():
        unit = op.entities.get(uid) if isinstance(uid, str) else None
        if (unit is None or unit.hp <= 0 or unit.kind not in UNITS
                or not unit.order or unit.order[0] not in MOVING_ORDERS
                or type(age) is not int or not 1 <= age <= min(MAX_WAIT, op.tick)):
            raise ValueError('invalid saved traffic wait')
        if unit.order[0] in ('move', 'attack_move', 'investigate') and unit.pos == unit.order[1]:
            raise ValueError('arrived unit cannot retain traffic wait')
        restored[uid] = age
    return restored
