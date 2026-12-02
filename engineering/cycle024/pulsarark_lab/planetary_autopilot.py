"""Bounded RTS command assistance. Same Operation APIs, resources and fog.

Manual: no automatic player orders. Assist: only orders idle mobile units and
never spends credits. Auto: manages the economy, production, repairs and combat.
The trusted simulation scheduler alone invokes this controller; it cannot tick,
settle a battle, change ownership or grant any resources.
"""
from .planetary_operations import UNITS, BUILDINGS, REPAIR_COST, REPAIR_RANGE
from .planetary_tactics import visible_distances, approach_distance
from . import rts_rules

MODES = ('manual', 'assist', 'auto')
MAX_ORDERS = 16


def apply(op, mode, budget=MAX_ORDERS):
    version=rts_rules.validate_version(getattr(op,'ruleset',1))
    if version>=rts_rules.CARGO_VERSION:
        return apply_side(op,'human',mode,budget)
    if not isinstance(mode, str) or mode not in MODES or type(budget) is not int or not 0 <= budget <= MAX_ORDERS:
        raise ValueError('invalid RTS control mode/budget')
    if mode == 'manual' or not budget or op.winner is not None:
        return 0
    side = 'human'; used = 0
    combined_arms = getattr(op,'ruleset',1)==rts_rules.VERSION
    def owned():
        return sorted((e for e in op.entities.values() if e.side == side), key=lambda e:e.id)
    def issue(fn,*args):
        nonlocal used
        if used >= budget:return False
        try:fn(*args)
        except ValueError:return False
        used += 1
        return True
    def harvesters_pending():
        return any(q[0] == 'harvester' for f, queue in op.queues.items()
                   if f in op.entities and op.entities[f].side == side for q in queue)
    if mode == 'auto':
        # Keep the price of a replacement when every miner is at immediate
        # risk. Do not delay the initial defence by holding idle cash while
        # healthy miners can fund the economy. Enemy cooldowns/orders are not
        # inspected: this is a conservative estimate from visible weapons.
        known = op.visible(side)
        threats = [e for e in op.entities.values() if e.side != side and e.id in known
                   and e.kind in UNITS and UNITS[e.kind][3]]
        miners = [e for e in owned() if e.kind == 'harvester']
        at_risk = all(e.hp <= sum((rts_rules.damage(t.kind,e.kind) if combined_arms else UNITS[t.kind][3]) for t in threats
                                 if op._distance(e.pos, t.pos) <= UNITS[t.kind][2])
                      for e in miners)
        recovery_reserve = (UNITS['harvester'][0] if at_risk and not harvesters_pending()
                            and any(v > 0 for v in op.deposits.values()) else 0)
        # One infrastructure order per tick; retain enough credits for a harvester.
        for kind in ('generator','refinery','factory'):
            if any(e.kind == kind for e in owned()):continue
            if combined_arms and not op._requirements_met(side,kind):continue
            reserve = (UNITS['harvester'][0] if not harvesters_pending()
                       and not any(e.kind == 'harvester' for e in owned()) else 0)
            reserve = max(reserve, recovery_reserve)
            if op.credits[side] < BUILDINGS[kind][0] + reserve:continue
            cells=sorted({n for e in owned() if e.kind in BUILDINGS
                          and (not combined_arms or e.ready<=op.tick) for n in op._neighbors(e.pos)
                          if op._free(n) and n not in op.deposits and n != op.objective},
                         key=lambda p:(op._distance(p,op.starts[side]),p))
            if cells and issue(op.build,side,kind,cells[0]):break
        # Repair a nearby damaged unit if affordable; never auto-spend in assist mode.
        for mechanic in owned():
            if used>=budget or op.credits[side]<REPAIR_COST+recovery_reserve:break
            if mechanic.kind!='harvester' or mechanic.ready>op.tick or mechanic.repair_ready>op.tick:continue
            targets=[e for e in owned() if e.id!=mechanic.id and e.kind in UNITS and
                     e.hp<UNITS[e.kind][1] and op._distance(e.pos,mechanic.pos)<=REPAIR_RANGE]
            if targets:
                unit=min(targets,key=lambda e:(e.hp/UNITS[e.kind][1],e.id))
                issue(op.repair,side,mechanic.id,unit.id)
        for factory in owned():
            if used>=budget:break
            if factory.kind!='factory' or not op.powered(side) or op.queues.get(factory.id):continue
            if combined_arms and not op._factory_available(factory):continue
            if not any(e.kind=='harvester' for e in owned()) and not harvesters_pending():
                issue(op.train,side,factory.id,'harvester')
            else:
                reserve = 0 if harvesters_pending() else recovery_reserve
                kind=next((k for k in ('warden','rover','scout') if op.credits[side]>=UNITS[k][0]+reserve),None)
                if kind:issue(op.train,side,factory.id,kind)
    # Use only visible enemy identities and occupancy. Assist retains every
    # existing player order. Auto also replaces orders whose known route has
    # become blocked or whose deposit is depleted.
    visible=op.visible(side)
    enemies=[e for e in op.entities.values() if e.side!=side and e.id in visible]
    contest_center=(mode=='auto' and combined_arms and any(
        e.kind in UNITS and UNITS[e.kind][3] and op._distance(e.pos,op.objective)<=1
        for e in enemies))
    occupied={e.pos for e in op.entities.values() if e.id in visible}
    reservations={e.id:e.order[1] for e in owned() if e.order and e.order[0]=='move'}
    objective_cells=sorted({op.objective,*op._neighbors(op.objective)},key=lambda p:(op._distance(p,op.objective),p))
    distance_fields = {}
    def unit_path(unit, target, reach=0):
        if unit.id not in distance_fields:
            distance_fields[unit.id] = visible_distances(op, unit, visible)
        return approach_distance(distance_fields[unit.id], target, reach)
    for unit in owned():
        if used>=budget:break
        if unit.kind not in UNITS:continue
        if mode == 'assist' and unit.order is not None:continue
        def path(target, reach=0):
            return unit_path(unit, target, reach)
        def hold_if_stale():
            # Use the normal API and budget rather than clearing an order by
            # directly mutating the checkpoint. The next tick clears the hold.
            if unit.order is not None and unit.order != ('move', unit.pos):
                if issue(op.command, side, unit.id, 'move', unit.pos):
                    reservations[unit.id] = unit.pos
        if unit.kind=='harvester':
            if unit.order is not None:
                kind, target = unit.order
                if kind == 'move' and path(target) is not None:continue
                if (kind == 'harvest' and op.deposits.get(target, 0) > 0
                        and path(target, 1) is not None):continue
            deposits=[(path(p, 1), p) for p,remaining in op.deposits.items() if remaining>0]
            deposits=[(distance,p) for distance,p in deposits if distance is not None]
            if deposits:
                goal=min(deposits)[1]
                if issue(op.command,side,unit.id,'harvest',goal):reservations.pop(unit.id,None)
            else:hold_if_stale()
            continue
        if not UNITS[unit.kind][3]:continue
        if contest_center and op._distance(unit.pos,op.objective)>1:
            # A visible armed opponent on the point can finish capture while
            # ranged attackers stop outside it. Contest through a normal move,
            # using only known occupancy; once inside, resume ordinary combat.
            reserved={p for uid,p in reservations.items() if uid != unit.id}
            goals=[(path(p),p) for p in objective_cells if op._inside(p)
                   and p not in op.blocked and p not in occupied and p not in reserved]
            goals=[(distance,p) for distance,p in goals if distance is not None]
            if goals:
                goal=min(goals)[1]
                if unit.order!=('move',goal):
                    if issue(op.command,side,unit.id,'move',goal):reservations[unit.id]=goal
                continue
        if unit.order is not None:
            kind, target = unit.order
            if kind == 'move' and not enemies and path(target) is not None:continue
            if kind == 'attack':
                enemy = next((e for e in enemies if e.id == target), None)
                # Preserve the original firing cadence: Operation clears a
                # lost/dead target during its normal tick. Replan a live
                # target only when its known firing positions are blocked.
                if enemy is None or path(enemy.pos, UNITS[unit.kind][2]) is not None:continue
        targets=[(path(e.pos,UNITS[unit.kind][2]),op._distance(unit.pos,e.pos),e.id) for e in enemies]
        targets=[t for t in targets if t[0] is not None]
        if targets:
            target=min(targets)[2]
            if issue(op.command,side,unit.id,'attack',target):reservations.pop(unit.id,None)
        elif op._distance(unit.pos,op.objective)>1:
            reserved={p for uid,p in reservations.items() if uid != unit.id}
            goals=[(path(p),p) for p in objective_cells if op._inside(p) and p not in op.blocked and p not in occupied and p not in reserved]
            goals=[(distance,p) for distance,p in goals if distance is not None]
            if goals:
                goal=min(goals)[1]
                if issue(op.command,side,unit.id,'move',goal):reservations[unit.id]=goal
            else:hold_if_stale()
        else:hold_if_stale()
    return used


def apply_side(op, side, mode, budget=MAX_ORDERS):
    """Shared cargo-era controller; earlier policies retain their original rules."""
    version=getattr(op,'ruleset',1)
    if (type(version) is not int or version not in rts_rules.SUPPORTED
            or version<rts_rules.CARGO_VERSION or not isinstance(side,str) or side not in ('human','android')
            or not isinstance(mode,str) or mode not in MODES or type(budget) is not int
            or not 0<=budget<=MAX_ORDERS):
        raise ValueError('invalid RTS control mode/budget/side/ruleset')
    if mode=='manual' or not budget or op.winner is not None:
        return 0
    from .rts_strategy import run
    return run(op,side,mode,budget)
