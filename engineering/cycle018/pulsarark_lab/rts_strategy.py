"""Ruleset-3/4 plans and commands over own assets and visible opponents only.

A production plan is an intention, not a second wallet or prepaid purchase.
Only Operation.build/train/command/repair may spend credits or issue orders.
Both sides use this controller. No damage, speed, price or resource bonus is
granted to an automated side; only the trusted scheduler can advance time.
"""
from collections import Counter

from .planetary_operations import UNITS, BUILDINGS, REPAIR_COST, REPAIR_RANGE
from .planetary_tactics import visible_distances, approach_distance
from . import rts_rules


PLAN_REASONS=('economy_recovery','initial_defense','counter_armor',
              'siege_support','combined_arms')
ARMY_WEIGHTS={'scout':2,'rover':2,'warden':1}


def _owned(op,side):
    return sorted((e for e in op.entities.values() if e.side==side),key=lambda e:e.id)


def _counts(op,side):
    counts=Counter(e.kind for e in _owned(op,side) if e.kind in UNITS)
    for factory,queue in op.queues.items():
        if factory in op.entities and op.entities[factory].side==side:
            counts.update(item[0] for item in queue)
    return counts


def _desired(op,side,enemies):
    """Choose a role by known needs, independently of current affordability."""
    counts=_counts(op,side)
    if not counts['harvester'] and any(value>0 for value in op.deposits.values()):
        return 'harvester','economy_recovery'
    armored=sum(e.kind in UNITS and rts_rules.ARMOR[e.kind]=='armored' for e in enemies)
    if armored and counts['rover']<min(2,armored):
        return 'rover','counter_armor'
    armed=sum(counts[kind] for kind in ARMY_WEIGHTS)
    if not armed:return 'scout','initial_defense'
    if armed>=2 and not counts['warden'] and any(e.kind in BUILDINGS for e in enemies):
        return 'warden','siege_support'
    # The first scout funds reconnaissance; the next planned role is a rover.
    # Thereafter fill a 2:2:1 screen/armor/siege mix, counting paid queues too.
    if not counts['rover']:return 'rover','combined_arms'
    order=('scout','rover','warden')
    kind=min(order,key=lambda key:(counts[key]/ARMY_WEIGHTS[key],order.index(key)))
    return kind,'combined_arms'


def _production_plan(op,side,enemies):
    desired=_desired(op,side,enemies)
    current=op.production_plans.get(side)
    counts=_counts(op,side)
    queued={item[0] for uid,queue in op.queues.items()
            if uid in op.entities and op.entities[uid].side==side for item in queue}
    replace=(current is None or desired[0]=='harvester'
             or (current['unit']=='harvester' and counts['harvester']>0)
             or current['unit'] in queued
             or (desired[1]=='counter_armor' and current['unit']!='rover')
             or (desired[1]=='siege_support' and current['reason']=='combined_arms'))
    # Keep the chosen role through loss of enemy visibility and partial income.
    # Repeated calls do not refresh its age while it is still the same intent.
    if replace:
        if not current or (current['unit'],current['reason'])!=desired:
            current={'unit':desired[0],'reason':desired[1],'since_tick':op.tick}
            op.production_plans[side]=current
    # Once the finite economy is entirely exhausted, an unaffordable goal
    # cannot receive future cargo. Use the remaining paid budget if possible.
    if (current and op.credits[side]<UNITS[current['unit']][0]
            and not any(value>0 for value in op.deposits.values())
            and not any(e.cargo>0 for e in _owned(op,side) if e.kind=='harvester')):
        candidates=[kind for kind in ARMY_WEIGHTS if UNITS[kind][0]<=op.credits[side]]
        if not candidates:
            op.production_plans.pop(side,None)
            return None
        kind=max(candidates,key=lambda key:(UNITS[key][0],key))
        current={'unit':kind,'reason':'combined_arms','since_tick':op.tick}
        op.production_plans[side]=current
    return current


def _recovery_reserve(op,side,enemies):
    """Price of an unpaid missing/immediately threatened economic replacement."""
    if not any(value>0 for value in op.deposits.values()):return 0
    own=_owned(op,side)
    if any(item[0]=='harvester' for uid,queue in op.queues.items()
           if uid in op.entities and op.entities[uid].side==side for item in queue):return 0
    miners=[e for e in own if e.kind=='harvester']
    threats=[e for e in enemies if e.kind in UNITS and UNITS[e.kind][3]]
    if not miners or all(e.hp<=sum(rts_rules.damage(t.kind,e.kind) for t in threats
                                 if op._distance(e.pos,t.pos)<=UNITS[t.kind][2])
                         for e in miners):
        return UNITS['harvester'][0]
    return 0


def _infrastructure(op,side):
    own=_owned(op,side)
    # Finish an already paid generator before ordering another. Existing
    # completed generators may still require reinforcement after expansion.
    if not op.powered(side) and not any(e.kind=='generator' and e.ready>op.tick for e in own):
        return 'generator'
    for kind in ('generator','refinery','factory'):
        if not any(e.kind==kind for e in own):return kind
    return None


def _build_cells(op,side,visible):
    occupied={e.pos for e in op.entities.values() if e.id in visible}
    cells=set()
    for e in _owned(op,side):
        if e.kind not in BUILDINGS or e.ready>op.tick:continue
        x,y=e.pos
        for dx in range(-2,3):
            for dy in range(-2+abs(dx),3-abs(dx)):
                p=x+dx,y+dy
                if (op._inside(p) and p not in op.blocked and p not in occupied
                        and p not in op.deposits and p!=op.objective):cells.add(p)
    return sorted(cells,key=lambda p:(op._distance(p,op.starts[side]),p))


def run(op,side,mode,budget):
    """Validated entry is planetary_autopilot.apply_side; never advance time."""
    used=0
    def issue(fn,*args):
        nonlocal used
        if used>=budget:return False
        try:fn(*args)
        except ValueError:return False
        used+=1
        return True
    def visible_enemies():
        known=op.visible(side)
        return known,[e for e in op.entities.values() if e.side!=side and e.id in known]

    visible,enemies=visible_enemies()
    if mode=='auto':
        reserve=_recovery_reserve(op,side,enemies)
        infrastructure=_infrastructure(op,side)
        if (infrastructure and op._requirements_met(side,infrastructure)
                and op.credits[side]>=BUILDINGS[infrastructure][0]+reserve):
            for pos in _build_cells(op,side,visible):
                if issue(op.build,side,infrastructure,pos):break
        visible,enemies=visible_enemies()
        reserve=_recovery_reserve(op,side,enemies)
        plan=_production_plan(op,side,enemies)
        if plan:
            kind=plan['unit']
            reserve_for_purchase=0 if kind=='harvester' else reserve
            for factory in _owned(op,side):
                if used>=budget:break
                if (not op._factory_available(factory) or op.queues.get(factory.id)
                        or op.credits[side]<UNITS[kind][0]+reserve_for_purchase):continue
                if issue(op.train,side,factory.id,kind):
                    op.production_plans.pop(side,None)
                    break  # One planned purchase per tick; count this queue next time.
        # Repairs may use only money beyond the next infrastructure/unit goal
        # and economic replacement. Earmarking never changes the actual wallet.
        infrastructure=_infrastructure(op,side)
        next_kind=(op.production_plans.get(side) or {'unit':_desired(op,side,enemies)[0]})['unit']
        protected=UNITS[next_kind][0]+(0 if next_kind=='harvester' else reserve)
        if infrastructure:protected+=BUILDINGS[infrastructure][0]
        for mechanic in _owned(op,side):
            if used>=budget or op.credits[side]<REPAIR_COST+protected:break
            if mechanic.kind!='harvester' or mechanic.ready>op.tick or mechanic.repair_ready>op.tick:continue
            targets=[e for e in _owned(op,side) if e.id!=mechanic.id and e.kind in UNITS
                     and e.hp<UNITS[e.kind][1] and op._distance(e.pos,mechanic.pos)<=REPAIR_RANGE]
            if targets:
                target=min(targets,key=lambda e:(e.hp/UNITS[e.kind][1],e.id))
                issue(op.repair,side,mechanic.id,target.id)

    visible,enemies=visible_enemies()
    occupied={e.pos for e in op.entities.values() if e.id in visible}
    own=_owned(op,side)
    tactical=op.ruleset==4
    reserved_orders=('move','attack_move','hold') if tactical else ('move',)
    reservations={e.id:e.order[1] for e in own if e.order and e.order[0] in reserved_orders}
    objective_cells={op.objective,*op._neighbors(op.objective)}
    contest_center=(mode=='auto' and any(e.kind in UNITS and UNITS[e.kind][3]
                    and op._distance(e.pos,op.objective)<=1 for e in enemies))
    distance_fields={}
    for unit in own:
        if used>=budget:break
        if unit.kind not in UNITS or (mode=='assist' and unit.order is not None):continue
        def path(target,reach=0):
            if unit.id not in distance_fields:
                distance_fields[unit.id]=visible_distances(op,unit,visible)
            return approach_distance(distance_fields[unit.id],target,reach)
        def hold_if_stale():
            if unit.order is not None and unit.order!=('move',unit.pos):
                if issue(op.command,side,unit.id,'move',unit.pos):reservations[unit.id]=unit.pos
        if unit.kind=='harvester':
            if unit.order is not None:
                kind,target=unit.order
                # The logistics state machine owns every loaded return/unload
                # leg, including a depleted source or a missing refinery.
                if kind=='return' or (kind=='harvest' and unit.cargo>0):continue
                if kind=='move' and path(target) is not None:continue
                if kind=='harvest' and op.deposits.get(target,0)>0 and path(target,1) is not None:continue
            if unit.cargo>0:
                refineries=[(path(e.pos,1),e.id) for e in own
                            if e.kind=='refinery' and e.ready<=op.tick]
                refineries=[(distance,uid) for distance,uid in refineries if distance is not None]
                if refineries:
                    target=min(refineries)[1]
                    if issue(op.command,side,unit.id,'return',target):reservations.pop(unit.id,None)
                continue
            deposits=[(path(pos,1),pos) for pos,value in op.deposits.items() if value>0]
            deposits=[(distance,pos) for distance,pos in deposits if distance is not None]
            if deposits:
                target=min(deposits)[1]
                if issue(op.command,side,unit.id,'harvest',target):reservations.pop(unit.id,None)
            else:hold_if_stale()
            continue
        if not UNITS[unit.kind][3]:continue
        if tactical and mode=='auto':
            from .rts_objective_strategy import guard_objective
            guard_objective(op,side,unit,path,occupied,reservations,issue,contest_center)
            continue
        if contest_center and op._distance(unit.pos,op.objective)>1:
            reserved={pos for uid,pos in reservations.items() if uid!=unit.id}
            goals=[(path(pos),pos) for pos in objective_cells if op._inside(pos)
                   and pos not in op.blocked and pos not in occupied and pos not in reserved]
            goals=[(distance,pos) for distance,pos in goals if distance is not None]
            if goals:
                target=min(goals)[1]
                if unit.order!=('move',target):
                    if issue(op.command,side,unit.id,'move',target):reservations[unit.id]=target
                continue
        if unit.order is not None:
            kind,target=unit.order
            if kind=='move' and not enemies and path(target) is not None:continue
            if kind=='attack':
                enemy=next((e for e in enemies if e.id==target),None)
                if enemy is None or path(enemy.pos,UNITS[unit.kind][2]) is not None:continue
        targets=[(path(e.pos,UNITS[unit.kind][2]),op._distance(unit.pos,e.pos),e.id) for e in enemies]
        targets=[target for target in targets if target[0] is not None]
        if targets:
            target=min(targets)[2]
            if issue(op.command,side,unit.id,'attack',target):reservations.pop(unit.id,None)
        elif op._distance(unit.pos,op.objective)>1:
            reserved={pos for uid,pos in reservations.items() if uid!=unit.id}
            goals=[(path(pos),pos) for pos in objective_cells if op._inside(pos)
                   and pos not in op.blocked and pos not in occupied and pos not in reserved]
            goals=[(distance,pos) for distance,pos in goals if distance is not None]
            if goals:
                target=min(goals)[1]
                if issue(op.command,side,unit.id,'move',target):reservations[unit.id]=target
            else:hold_if_stale()
        else:hold_if_stale()
    return used
