"""Ruleset-5 single-slot unloading, ordered by physical arrival.

Only the ordered IDs of adjacent waiting carriers are persistent. A fresh tick
snapshot fixes each refinery's one possible service recipient before movement;
finishing or losing that recipient cannot serve a second carrier in the tick.
Routes use public terrain and visible occupancy, never hidden distant blockers.
V6 uses side-relative geometry for equal route lengths and arrival ties.
"""
from . import planetary_spatial as spatial
from .planetary_tactics import visible_distances

VERSION = 5
RETURN_STATES = frozenset(('returning', 'unloading', 'waiting_refinery',
                           'waiting_power', 'waiting_queue'))


def returning(op, unit):
    """Whether a loaded carrier currently intends to deliver its cargo."""
    from .planetary_logistics import CAPACITY
    if unit.kind != 'harvester' or unit.cargo <= 0 or not unit.order:
        return False
    kind, target = unit.order
    return (kind == 'return' or (kind == 'harvest' and
            (unit.cargo >= CAPACITY or op.deposits.get(target, 0) <= 0
             or unit.cargo_state in RETURN_STATES)))


def _eligible(op, unit, refinery):
    return (unit is not None and refinery is not None
            and unit.hp > 0 and refinery.hp > 0
            and unit.ready <= op.tick and refinery.ready <= op.tick
            and refinery.kind == 'refinery' and unit.side == refinery.side
            and unit.delivery_target == refinery.id and returning(op, unit)
            and spatial.distance(op, unit, refinery) == 1)


def detach(op, unit):
    """Cancel an owned carrier's service place without losing its cargo."""
    for rid, queue in list(op.refinery_queues.items()):
        if unit.id in queue:
            remaining = [uid for uid in queue if uid != unit.id]
            if remaining:
                op.refinery_queues[rid] = remaining
            else:
                del op.refinery_queues[rid]
    unit.unload_remaining = 0
    # Keep the prepared head for this tick. Its replacement must wait until
    # the next prepare_tick, even if the old head finished or was reassigned.


def cleanup(op):
    """Remove dead/interrupted service entries without promoting mid-tick."""
    for rid, queue in list(op.refinery_queues.items()):
        refinery = op.entities.get(rid)
        valid = []
        for uid in queue:
            unit = op.entities.get(uid)
            if _eligible(op, unit, refinery):
                valid.append(uid)
                continue
            if unit is not None:
                unit.unload_remaining = 0
                if (unit.delivery_target == rid and (refinery is None
                        or refinery.kind != 'refinery' or refinery.hp <= 0
                        or refinery.side != unit.side)):
                    unit.delivery_target = None
                    if returning(op, unit):
                        unit.cargo_state = 'waiting_refinery'
        if valid:
            op.refinery_queues[rid] = valid
        else:
            del op.refinery_queues[rid]


def _destination(op, unit):
    """Choose a usable receiver and its reachable cardinal perimeter cell."""
    refineries = {e.id: e for e in op.entities.values()
                  if e.side == unit.side and e.kind == 'refinery'
                  and e.hp > 0 and e.ready <= op.tick}
    if not refineries:
        detach(op, unit)
        unit.delivery_target = None
        unit.cargo_state = 'waiting_refinery'
        return None
    distances = visible_distances(op, unit, op.visible(unit.side))
    routes = {}
    for rid, refinery in refineries.items():
        candidates = [(distances[cell], cell) for cell in spatial.perimeter(op, refinery)
                      if cell in distances]
        if candidates:
            if op.ruleset >= 6:
                from .planetary_layout import local_key
                routes[rid] = min(candidates, key=lambda item: (item[0], local_key(op, unit.side, item[1])))
            else:
                routes[rid] = min(candidates)
    if not routes:
        detach(op, unit)
        if unit.delivery_target not in refineries:
            unit.delivery_target = None
        unit.cargo_state = 'waiting_route'
        return None
    def receiver_key(key):
        position = refineries[key].pos
        if op.ruleset >= 6:
            from .planetary_layout import local_key
            position = local_key(op, unit.side, position, 'refinery')
        return routes[key][0], position
    rid = unit.delivery_target if unit.delivery_target in routes else min(routes, key=receiver_key)
    if rid != unit.delivery_target:
        detach(op, unit)
        unit.delivery_target = rid
    return refineries[rid], routes[rid][1]


def prepare_tick(op):
    """Snapshot all arrivals before any survivor moves or unloads this tick."""
    cleanup(op)
    if getattr(op, '_refinery_service_tick', None) == op.tick:
        return
    arrivals = {}
    for unit in op.entities.values():
        if unit.hp <= 0 or unit.ready > op.tick or not returning(op, unit):
            continue
        destination = _destination(op, unit)
        if destination is None:
            continue
        refinery, _ = destination
        if spatial.distance(op, unit, refinery) != 1:
            continue
        queue = op.refinery_queues.get(refinery.id, ())
        if unit.id not in queue:
            arrivals.setdefault(refinery.id, []).append(unit)
    for rid, units in arrivals.items():
        # Valid entities occupy distinct cells. Position resolves a same-tick
        # arrival tie without granting priority to side names or entity IDs.
        def arrival_key(entity):
            if op.ruleset >= 6:
                from .planetary_layout import local_key
                return local_key(op, entity.side, entity.pos)
            return entity.pos
        op.refinery_queues.setdefault(rid, []).extend(
            unit.id for unit in sorted(units, key=arrival_key))
    op._refinery_service_tick = op.tick
    op._refinery_service_heads = {rid: queue[0] for rid, queue in op.refinery_queues.items()}
    op._refinery_serviced = set()


def unload_or_move(op, unit):
    """Perform at most one move or one permitted unload action for a carrier."""
    from .planetary_logistics import UNLOAD_TICKS, _finish_return
    destination = _destination(op, unit)
    if destination is None:
        return
    refinery, goal = destination
    if spatial.distance(op, unit, refinery) != 1:
        detach(op, unit)
        unit.cargo_state = 'returning'
        if op.ruleset >= 6:
            # Keep all valid service edges as goals if a would-be moving ally
            # turns out to stay on the initially closest perimeter cell.
            op._move_toward(unit, refinery.pos, 1, target_entity=refinery)
        else:
            op._move_toward(unit, goal)
        return
    rid = refinery.id
    queue = op.refinery_queues.get(rid, ())
    heads = getattr(op, '_refinery_service_heads', {})
    if (getattr(op, '_refinery_service_tick', None) != op.tick
            or heads.get(rid) != unit.id or not queue or queue[0] != unit.id):
        unit.cargo_state = 'waiting_queue'
        return
    if rid in op._refinery_serviced:
        return
    op._refinery_serviced.add(rid)
    if not op.powered(unit.side):
        unit.cargo_state = 'waiting_power'
        return
    unit.cargo_state = 'unloading'
    if unit.unload_remaining == 0:
        unit.unload_remaining = UNLOAD_TICKS
    unit.unload_remaining -= 1
    if unit.unload_remaining == 0:
        _finish_return(op, unit)


def cargo_view(op, unit):
    """Additional owned-cargo telemetry; no mutation or enemy projection."""
    queue = op.refinery_queues.get(unit.delivery_target, ())
    return {'queue_position': queue.index(unit.id) + 1 if unit.id in queue else None,
            'queue_length': len(queue)}


def refinery_view(op, refinery):
    """The caller includes this only for an owned refinery."""
    queue = list(op.refinery_queues.get(refinery.id, ()))
    head = op.entities.get(queue[0]) if queue else None
    return {'slots': 1, 'queue': queue, 'head': head.id if head else None,
            'unload_remaining': head.unload_remaining if head else 0,
            'powered': op.powered(refinery.side)}


def validate_saved(op, queues):
    """Validate trusted checkpoint data; never silently clean or repair it."""
    if not isinstance(queues, dict):
        raise ValueError('invalid saved refinery queues')
    restored = {}
    members = set()
    for rid, queue in queues.items():
        refinery = op.entities.get(rid) if isinstance(rid, str) else None
        if (refinery is None or refinery.kind != 'refinery' or refinery.hp <= 0
                or refinery.ready > op.tick or not isinstance(queue, list) or not queue):
            raise ValueError('invalid saved refinery queue')
        for index, uid in enumerate(queue):
            if not isinstance(uid, str) or uid in members:
                raise ValueError('duplicate or invalid saved refinery member')
            unit = op.entities.get(uid)
            if not _eligible(op, unit, refinery):
                raise ValueError('invalid saved refinery member')
            if index and unit.unload_remaining:
                raise ValueError('only the refinery head may be unloading')
            members.add(uid)
        restored[rid] = list(queue)
    for unit in op.entities.values():
        if (unit.unload_remaining or unit.cargo_state == 'waiting_queue') and unit.id not in members:
            raise ValueError('unloading carrier is missing its saved refinery queue')
    return restored
