"""Ruleset-4 shooting and tactical orders on one authoritative tick snapshot.

Production finishes before this phase. Shots use the same pre-movement
positions, readiness and visibility; all prepared shots land before any death
is removed. Survivors that did not shoot can then move or handle cargo.
Movement is still sequential and collision checked, not simultaneous movement.
"""
from collections import Counter
from dataclasses import dataclass

from . import rts_rules, planetary_logistics

TACTICAL_COMMANDS = ('stop', 'hold', 'attack_move')


def catalogue():
    """Return a fresh public capability list, without entity-specific data."""
    return [
        {'id': 'stop', 'name': 'Стоп', 'target': 'none', 'armed_only': False},
        {'id': 'hold', 'name': 'Удерживать', 'target': 'none', 'armed_only': False},
        {'id': 'attack_move', 'name': 'Двигаться с атакой',
         'target': 'position', 'armed_only': True},
    ]


@dataclass(frozen=True)
class _Snapshot:
    id: str
    side: str
    kind: str
    pos: tuple
    hp: int
    ready: int
    order: tuple | None


def _visible_enemy(shooter, target, snapshot, visibility):
    enemy = snapshot.get(target)
    return (enemy if enemy is not None and enemy.side != shooter.side
            and enemy.hp > 0 and enemy.id in visibility[shooter.side] else None)


def _in_range_target(op, shooter, snapshot, visibility, units):
    kind, target = shooter.order
    reach = units[shooter.kind][2]
    if kind == 'attack':
        enemy = _visible_enemy(shooter, target, snapshot, visibility)
        return enemy if enemy and op._distance(shooter.pos, enemy.pos) <= reach else None
    if kind not in ('hold', 'attack_move'):
        return None
    enemies = (enemy for enemy in snapshot.values()
               if enemy.side != shooter.side and enemy.hp > 0
               and enemy.id in visibility[shooter.side]
               and op._distance(shooter.pos, enemy.pos) <= reach)
    # Distance and public geometry determine acquisition, never side spelling,
    # entity insertion order, hidden opponents or their inventories.
    return min(enemies, key=lambda enemy: (op._distance(shooter.pos, enemy.pos),
                                          enemy.pos, enemy.kind), default=None)


def resolve_units(op):
    """Resolve one v4 unit phase; the caller owns tick and capture progress."""
    # Runtime import avoids a module cycle while keeping the existing catalogue
    # the single source of unit ranges, cooldowns and armed/unarmed status.
    from .planetary_operations import UNITS, SIDES

    snapshot = {e.id: _Snapshot(e.id, e.side, e.kind, e.pos, e.hp, e.ready, e.order)
                for e in op.entities.values()}
    visibility = {side: op.visible(side) for side in SIDES}
    eligible = {uid: e for uid, e in snapshot.items()
                if e.kind in UNITS and e.hp > 0 and e.ready <= op.tick and e.order}
    shots = []
    for uid, shooter in eligible.items():
        if shooter.order[0] == 'attack' and _visible_enemy(
                shooter, shooter.order[1], snapshot, visibility) is None:
            op.entities[uid].order = None
        if not UNITS[shooter.kind][3]:
            continue
        target = _in_range_target(op, shooter, snapshot, visibility, UNITS)
        if target is not None:
            shots.append((uid, target.id, rts_rules.damage(shooter.kind, target.kind)))

    damage = Counter()
    fired = set()
    for uid, target, amount in shots:
        fired.add(uid)
        op.entities[uid].ready = op.tick + UNITS[snapshot[uid].kind][4]
        damage[target] += amount
    for uid, amount in damage.items():
        op.entities[uid].hp -= amount
    destroyed = [uid for uid in damage if op.entities[uid].hp <= 0]
    destroyed_hq_sides = set()
    for uid in destroyed:
        entity = op.entities[uid]
        if entity.kind == 'hq':
            destroyed_hq_sides.add(entity.side)
        planetary_logistics.lost(op, entity)
        del op.entities[uid]
        op.queues.pop(uid, None)

    if destroyed_hq_sides:
        op.winner = ('draw' if len(destroyed_hq_sides) == len(SIDES)
                     else next(side for side in SIDES if side not in destroyed_hq_sides))
        return

    # An attack-move already at its destination becomes an explicit stationary
    # order even if it fired there or is waiting for its weapon cooldown.
    for entity in op.entities.values():
        if entity.order == ('attack_move', entity.pos):
            entity.order = ('hold', entity.pos)

    for uid in sorted(eligible):
        entity = op.entities.get(uid)
        if entity is None or uid in fired or entity.order is None:
            continue
        kind, target = entity.order
        if kind in ('stop', 'hold'):
            continue
        if kind in ('move', 'attack_move'):
            op._move_toward(entity, target)
            if entity.pos == target:
                entity.order = ('hold', target) if kind == 'attack_move' else None
                if entity.kind == 'harvester':
                    entity.cargo_state = 'idle'
        elif kind == 'attack':
            enemy = _visible_enemy(snapshot[uid], target, snapshot, visibility)
            if enemy is None or target not in op.entities:
                entity.order = None
            else:
                # Follow the target's legitimately observed start-of-tick
                # position, never a later hidden position from another move.
                op._move_toward(entity, enemy.pos, UNITS[entity.kind][2])
        elif kind in ('harvest', 'return'):
            planetary_logistics.tick(op, entity)
