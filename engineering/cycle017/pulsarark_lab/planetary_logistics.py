"""Ruleset-3 resource carriage, using ordinary movement and owned refineries.

Extraction transfers finite ore into a physical unit. Only a completed unload
converts that cargo into credits. This module never advances the world clock,
spawns a replacement, refunds an interrupted trip or examines hidden blockers
when choosing a destination. Actual movement remains server-authoritative.
"""
from .planetary_tactics import visible_distances, approach_distance

CAPACITY = 30
EXTRACTION = 5
UNLOAD_TICKS = 2
STATES = frozenset(('idle', 'manual', 'to_deposit', 'mining', 'returning',
                    'unloading', 'waiting_refinery', 'waiting_route', 'waiting_power'))
ENTITY_FIELDS = ('cargo', 'cargo_state', 'harvest_target', 'delivery_target', 'unload_remaining')


def catalogue():
    return {'cargo_capacity': CAPACITY, 'extraction_per_tick': EXTRACTION,
            'unload_ticks': UNLOAD_TICKS}


def view(unit):
    """Called only for an owned harvester; never include enemy cargo or route."""
    return {'amount': unit.cargo, 'capacity': CAPACITY, 'state': unit.cargo_state,
            'source': unit.harvest_target, 'refinery': unit.delivery_target,
            'unload_remaining': unit.unload_remaining}


def manual_move(unit):
    """An explicit move interrupts a job, without discarding its physical cargo."""
    unit.cargo_state = 'manual'
    unit.harvest_target = None
    unit.delivery_target = None
    unit.unload_remaining = 0


def harvest(op, unit, source):
    """Prepare a validated extraction order. Reissuing it is a new player intent."""
    unit.harvest_target = source
    unit.delivery_target = None
    unit.unload_remaining = 0
    unit.cargo_state = ('returning' if unit.cargo >= CAPACITY or
                        (unit.cargo > 0 and op.deposits[source] <= 0) else 'to_deposit')


def request_return(op, unit, target):
    """Validate every condition before changing the current order or unload."""
    refinery = op.entities.get(target) if isinstance(target, str) else None
    if (unit.kind != 'harvester' or unit.cargo <= 0 or refinery is None
            or refinery.side != unit.side or refinery.kind != 'refinery'
            or refinery.ready > op.tick):
        raise ValueError('return requires cargo and an owned completed refinery')
    # A manual return may interrupt a partially filled harvest job. Keep its
    # source so completion can resume it; manual_move explicitly clears it.
    unit.order = ('return', target)
    unit.delivery_target = target
    unit.unload_remaining = 0
    unit.cargo_state = 'returning'


def lost(op, unit):
    """Record cargo destroyed with its carrier exactly once before removal."""
    if unit.kind == 'harvester' and unit.cargo:
        op.logistics_totals[unit.side]['lost'] += unit.cargo
        unit.cargo = 0
        unit.unload_remaining = 0


def _finish_return(op, unit):
    amount = unit.cargo
    op.credits[unit.side] += amount
    op.logistics_totals[unit.side]['delivered'] += amount
    unit.cargo = 0
    unit.delivery_target = None
    unit.unload_remaining = 0
    source = unit.harvest_target
    if source in op.deposits and op.deposits[source] > 0:
        unit.order = ('harvest', source)
        unit.cargo_state = 'to_deposit'
    else:
        unit.order = None
        unit.harvest_target = None
        unit.cargo_state = 'idle'


def _return(op, unit):
    refineries = {e.id: e for e in op.entities.values()
                  if e.side == unit.side and e.kind == 'refinery' and e.ready <= op.tick}
    if not refineries:
        unit.delivery_target = None
        unit.unload_remaining = 0
        unit.cargo_state = 'waiting_refinery'
        return
    distances = visible_distances(op, unit, op.visible(unit.side))
    routes = {uid: approach_distance(distances, refinery.pos, 1)
              for uid, refinery in refineries.items()}
    routes = {uid: distance for uid, distance in routes.items() if distance is not None}
    if not routes:
        if unit.delivery_target not in refineries:
            unit.delivery_target = None
        unit.unload_remaining = 0
        unit.cargo_state = 'waiting_route'
        return
    # A currently usable destination remains stable even if another becomes
    # marginally closer. Destroyed/blocked destinations permit a real reroute.
    target = unit.delivery_target if unit.delivery_target in routes else min(
        routes, key=lambda uid: (routes[uid], uid))
    if target != unit.delivery_target:
        unit.delivery_target = target
        unit.unload_remaining = 0
    refinery = refineries[target]
    if op._distance(unit.pos, refinery.pos) > 1:
        unit.unload_remaining = 0
        unit.cargo_state = 'returning'
        op._move_toward(unit, refinery.pos, 1)
        return
    if not op.powered(unit.side):
        unit.cargo_state = 'waiting_power'
        return
    unit.cargo_state = 'unloading'
    if unit.unload_remaining == 0:
        unit.unload_remaining = UNLOAD_TICKS
    unit.unload_remaining -= 1
    if unit.unload_remaining == 0:
        _finish_return(op, unit)


def tick(op, unit):
    """Perform at most one movement, extraction or unloading action this tick."""
    kind, target = unit.order
    if (kind == 'return' or unit.cargo >= CAPACITY or
            (kind == 'harvest' and op.deposits.get(target, 0) <= 0 and unit.cargo > 0)
            or unit.cargo_state in ('returning', 'unloading', 'waiting_refinery', 'waiting_power')):
        if unit.cargo > 0:
            _return(op, unit)
        else:
            _finish_return(op, unit)
        return
    # The ordinary harvest command retains the source throughout its delivery
    # loop. Ore can be extracted while base power is down, but cannot be sold.
    source = unit.harvest_target = target
    if op.deposits.get(source, 0) <= 0:
        unit.order = None
        unit.harvest_target = None
        unit.delivery_target = None
        unit.unload_remaining = 0
        unit.cargo_state = 'idle'
        return
    distances = visible_distances(op, unit, op.visible(unit.side))
    if approach_distance(distances, source, 1) is None:
        unit.cargo_state = 'waiting_route'
        return
    if op._distance(unit.pos, source) > 1:
        unit.cargo_state = 'to_deposit'
        op._move_toward(unit, source, 1)
        return
    amount = min(EXTRACTION, CAPACITY - unit.cargo, op.deposits[source])
    op.deposits[source] -= amount
    unit.cargo += amount
    op.logistics_totals[unit.side]['extracted'] += amount
    unit.cargo_state = 'returning' if unit.cargo == CAPACITY or op.deposits[source] == 0 else 'mining'
