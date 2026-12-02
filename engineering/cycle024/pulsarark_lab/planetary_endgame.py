"""Ruleset-9 terminal reasons and a sufficient economic stalemate proof.

This is a trusted simulation rule, not an AI estimate or an inactivity timer.
Both sides receive an optimistic upper bound: their current credits, their
live cargo, and *all* remaining ore. Ore is deliberately counted for each side
without deducting travel, construction, power or replacement costs. If even
that bound cannot buy the cheapest armed unit, and neither living nor prepaid
armed units remain, neither side can attack a headquarters or capture a point.

The bound may leave other truly stuck battles active. It must not declare a
draw merely because production or movement is temporarily unavailable. Only
the terminal winner/reason/tick is public; financial evidence stays private.
"""
from . import rts_rules, planetary_layout

REASONS = frozenset(('economic_stalemate', 'mutual_destruction',
                     'hq_destroyed', 'objective_captured'))


def economic_stalemate(op):
    """Pure sufficient proof over trusted state, including paid production.

All live cargo and all ore are treated as immediately redeemable. An armed
queue vetoes the proof even if its factory has no power or its exit is blocked.
An unpaid production plan is neither a paid unit nor an additional wallet.
"""
    from .planetary_operations import SIDES, UNITS
    armed = {kind for kind, values in UNITS.items() if values[3] > 0}
    if any(entity.kind in armed and entity.hp > 0 for entity in op.entities.values()):
        return False
    if any(item[0] in armed for queue in op.queues.values() for item in queue):
        return False
    remaining_ore = sum(op.deposits.values())
    for side in SIDES:
        minimum_cost = min(op.unit_values(side,kind)[0] for kind in armed)
        cargo = sum(entity.cargo for entity in op.entities.values()
                    if entity.side == side and entity.hp > 0)
        if op.credits[side] + cargo + remaining_ore >= minimum_cost:
            return False
    return True


def finish(op, reason):
    """Record an outcome only after the authoritative tick selected a winner."""
    if (op.ruleset < rts_rules.ENDGAME_VERSION or reason not in REASONS
            or op.winner is None or op.outcome_reason is not None
            or op.finished_tick is not None):
        raise ValueError('invalid battle outcome transition')
    op.outcome_reason = reason
    op.finished_tick = op.tick


def public_result(op):
    """Fresh observer-independent outcome; no hidden economic breakdown."""
    if op.winner is None:
        return None
    return {'winner': op.winner, 'reason': op.outcome_reason, 'tick': op.finished_tick}


def _natural(value):
    return type(value) is int and value >= 0


def validate(op):
    """Reject inconsistent v9 private checkpoints without changing their state.

Call after entities, cargo, queues, deployment and observation memory have been
restored. This validates the extra terminal contract and the numerical inputs
on which the new proof depends; earlier rulesets keep their historical decoder.
An active checkpoint is allowed to satisfy the proof: GET/decode never ends a
battle, and trusted setup or the last accepted command may precede its tick.
"""
    from .planetary_operations import SIDES, UNITS, BUILDINGS
    if op.ruleset < rts_rules.ENDGAME_VERSION:
        return
    if not _natural(op.tick):
        raise ValueError('invalid saved outcome tick')
    if (not isinstance(op.credits, dict) or set(op.credits) != set(SIDES)
            or any(not _natural(value) for value in op.credits.values())):
        raise ValueError('invalid saved outcome credits')
    if (not isinstance(op.deposits, dict)
            or any(not op._inside(pos) or not _natural(value)
                   for pos, value in op.deposits.items())):
        raise ValueError('invalid saved outcome ore')
    if (not isinstance(op.capture, dict) or set(op.capture) != set(SIDES)
            or any(not _natural(value) or value > 15 for value in op.capture.values())
            or op.control not in (None, *SIDES)):
        raise ValueError('invalid saved outcome capture')
    headquarters = {side: 0 for side in SIDES}
    for entity in op.entities.values():
        values = op.entity_values(entity) if entity.kind in (*UNITS,*BUILDINGS) else None
        if (values is None or entity.side not in SIDES or type(entity.hp) is not int
                or not 0 < entity.hp <= values[1] or not _natural(entity.ready)
                or not _natural(entity.cargo)):
            raise ValueError('invalid saved outcome entity')
        if entity.kind == 'hq':
            headquarters[entity.side] += 1
    if any(count > 1 for count in headquarters.values()):
        raise ValueError('invalid saved outcome headquarters')
    if not isinstance(op.queues, dict):
        raise ValueError('invalid saved outcome production')
    for factory_id, queue in op.queues.items():
        factory = op.entities.get(factory_id)
        if (factory is None or factory.kind != 'factory' or not isinstance(queue, list)
                or len(queue) > 4):
            raise ValueError('invalid saved outcome production')
        for item in queue:
            if (not isinstance(item, (list, tuple)) or len(item) != 2
                    or not isinstance(item[0], str) or item[0] not in UNITS
                    or not _natural(item[1]) or item[1] > op.unit_values(factory.side,item[0])[6]):
                raise ValueError('invalid saved outcome production')
    if op.winner not in (None, *SIDES, 'draw'):
        raise ValueError('invalid saved battle winner')
    if op.winner is None:
        if (op.outcome_reason is not None or op.finished_tick is not None
                or any(count != 1 for count in headquarters.values())
                or any(value >= 15 for value in op.capture.values())):
            raise ValueError('invalid saved active outcome')
        return
    if (not isinstance(op.outcome_reason, str) or op.outcome_reason not in REASONS
            or not _natural(op.finished_tick) or op.finished_tick == 0
            or op.finished_tick != op.tick):
        raise ValueError('invalid saved terminal outcome')
    reason = op.outcome_reason
    if reason == 'mutual_destruction':
        consistent = op.winner == 'draw' and not any(headquarters.values())
    elif reason == 'hq_destroyed':
        consistent = (op.winner in SIDES and headquarters[op.winner] == 1
                      and all(headquarters[side] == 0 for side in SIDES if side != op.winner))
    else:
        consistent = all(count == 1 for count in headquarters.values())
        if reason == 'economic_stalemate':
            consistent = (consistent and op.winner == 'draw' and economic_stalemate(op)
                          and not any(op.capture.values()))
        else:
            occupants = {entity.side for entity in op.entities.values()
                         if entity.kind in UNITS and UNITS[entity.kind][3] > 0
                         and planetary_layout.in_capture_zone(op, entity.pos)}
            consistent = (consistent and op.winner in SIDES and op.control == op.winner
                          and op.capture[op.winner] == 15 and occupants == {op.winner}
                          and all(op.capture[side] == 0 for side in SIDES if side != op.winner))
    if reason != 'objective_captured' and any(value >= 15 for value in op.capture.values()):
        consistent = False
    if not consistent:
        raise ValueError('saved outcome reason does not match battle state')
