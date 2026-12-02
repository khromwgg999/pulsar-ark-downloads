"""Ruleset-4 shooting and tactical orders on one authoritative tick snapshot.

Production finishes before this phase. Shots use the same pre-movement
positions, readiness and visibility; all prepared shots land before any death
is removed. Survivors that did not shoot can then move or handle cargo.
V4/v5 movement remains sequential. V6 collects movement intentions and commits
safe displacements together after the unit/cargo phase.
"""
from collections import Counter
from dataclasses import dataclass

from . import rts_rules, planetary_logistics, planetary_spatial, planetary_movement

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
    reach = op.unit_values(shooter.side,shooter.kind)[2]
    if kind == 'attack':
        enemy = _visible_enemy(shooter, target, snapshot, visibility)
        return enemy if enemy and _distance(op,shooter,enemy) <= reach else None
    if kind not in ('hold', 'attack_move', 'investigate'):
        return None
    enemies = (enemy for enemy in snapshot.values()
               if enemy.side != shooter.side and enemy.hp > 0
               and enemy.id in visibility[shooter.side]
               and _distance(op,shooter,enemy) <= reach)
    # Distance and public geometry determine acquisition, never side spelling,
    # entity insertion order, hidden opponents or their inventories.
    def acquisition_key(enemy):
        position = enemy.pos
        if op.ruleset >= rts_rules.TRAFFIC_VERSION:
            from .planetary_layout import local_key
            position = local_key(op, shooter.side, enemy.pos, enemy.kind)
        return _distance(op, shooter, enemy), position, enemy.kind
    return min(enemies, key=acquisition_key, default=None)


def _distance(op, a, b):
    return (planetary_spatial.distance(op,a,b) if op.ruleset>=rts_rules.SPATIAL_VERSION
            else op._distance(a.pos,b.pos))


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
            shots.append((uid, target.id, op.attack_damage(shooter, target.kind)))

    damage = Counter()
    fired = set()
    for uid, target, amount in shots:
        fired.add(uid)
        op.entities[uid].ready = op.tick + op.unit_values(snapshot[uid].side,snapshot[uid].kind)[4]
        damage[target] += amount
    for uid, amount in damage.items():
        op.entities[uid].hp -= amount
    destroyed = [uid for uid in damage if op.entities[uid].hp <= 0]
    destroyed_hq_sides = set()
    for uid in destroyed:
        entity = op.entities[uid]
        if op.ruleset>=rts_rules.RECON_VERSION:
            from .planetary_recon import witnessed_destruction
            witnessed_destruction(op,uid,visibility)
        if entity.kind == 'hq':
            destroyed_hq_sides.add(entity.side)
        planetary_logistics.lost(op, entity)
        del op.entities[uid]
        op.queues.pop(uid, None)
        if op.ruleset>=rts_rules.SPATIAL_VERSION:
            op.rally_points.pop(uid,None)

    if op.ruleset>=rts_rules.SPATIAL_VERSION:
        planetary_logistics.cleanup(op)
    if op.ruleset>=rts_rules.TRAFFIC_VERSION:
        planetary_movement.cleanup(op)

    if destroyed_hq_sides:
        op.winner = ('draw' if len(destroyed_hq_sides) == len(SIDES)
                     else next(side for side in SIDES if side not in destroyed_hq_sides))
        return

    if op.ruleset>=rts_rules.TRAFFIC_VERSION:
        planetary_movement.begin(op, set(eligible) - fired)
    if op.ruleset>=rts_rules.SPATIAL_VERSION:
        planetary_logistics.prepare_tick(op)

    # An attack-move already at its destination becomes an explicit stationary
    # order even if it fired there or is waiting for its weapon cooldown.
    for entity in op.entities.values():
        if entity.order in (('attack_move', entity.pos), ('investigate', entity.pos)):
            entity.order = ('hold', entity.pos)

    for uid in sorted(eligible):
        entity = op.entities.get(uid)
        if entity is None or uid in fired or entity.order is None:
            continue
        kind, target = entity.order
        if kind in ('stop', 'hold'):
            continue
        if kind in ('move', 'attack_move', 'investigate'):
            if kind=='investigate':
                # The old coordinate may now be visibly occupied. Approach
                # its observed footprint rather than asking for an impossible
                # path into it. Never consult a hidden target's current pos.
                blocker=next((known for known in snapshot.values()
                              if known.id!=uid and known.id in visibility[entity.side]
                              and known.id in op.entities
                              and target in planetary_spatial.cells(op,known)),None)
                if blocker is not None:
                    reach=op.unit_values(entity.side,entity.kind)[2] if blocker.side!=entity.side else 1
                    op._move_toward(entity,blocker.pos,reach,target_entity=blocker)
                    if blocker.side==entity.side and _distance(op,entity,blocker)<=reach:
                        entity.order=('hold',entity.pos)
                    continue
            op._move_toward(entity, target)
            if entity.pos == target:
                entity.order = ('hold', target) if kind in ('attack_move','investigate') else None
                if entity.kind == 'harvester':
                    entity.cargo_state = 'idle'
        elif kind == 'attack':
            enemy = _visible_enemy(snapshot[uid], target, snapshot, visibility)
            if enemy is None or target not in op.entities:
                entity.order = None
            else:
                # Follow the target's legitimately observed start-of-tick
                # position, never a later hidden position from another move.
                if op.ruleset>=rts_rules.SPATIAL_VERSION:
                    op._move_toward(entity, enemy.pos, op.unit_values(entity.side,entity.kind)[2],target_entity=enemy)
                else:
                    op._move_toward(entity, enemy.pos, op.unit_values(entity.side,entity.kind)[2])
        elif kind in ('harvest', 'return'):
            planetary_logistics.tick(op, entity)
    if op.ruleset>=rts_rules.TRAFFIC_VERSION:
        planetary_movement.resolve(op)
