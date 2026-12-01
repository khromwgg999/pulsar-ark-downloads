"""Bounded RTS command assistance. Same Operation APIs, resources and fog.

Manual: no automatic player orders. Assist: only orders idle mobile units and
never spends credits. Auto: manages the economy, production, repairs and combat.
The trusted simulation scheduler alone invokes this controller; it cannot tick,
settle a battle, change ownership or grant any resources.
"""
from .planetary_operations import UNITS, BUILDINGS, REPAIR_COST, REPAIR_RANGE

MODES = ('manual', 'assist', 'auto')
MAX_ORDERS = 16


def apply(op, mode, budget=MAX_ORDERS):
    if not isinstance(mode, str) or mode not in MODES or type(budget) is not int or not 0 <= budget <= MAX_ORDERS:
        raise ValueError('invalid RTS control mode/budget')
    if mode == 'manual' or not budget or op.winner is not None:
        return 0
    side = 'human'; used = 0
    def owned():
        return sorted((e for e in op.entities.values() if e.side == side), key=lambda e:e.id)
    def issue(fn,*args):
        nonlocal used
        if used >= budget:return False
        try:fn(*args)
        except ValueError:return False
        used += 1
        return True
    if mode == 'auto':
        # One infrastructure order per tick; retain enough credits for a harvester.
        for kind in ('generator','refinery','factory'):
            if any(e.kind == kind for e in owned()):continue
            cells=sorted({n for e in owned() if e.kind in BUILDINGS for n in op._neighbors(e.pos)
                          if op._free(n) and n not in op.deposits and n != op.objective},
                         key=lambda p:(op._distance(p,op.starts[side]),p))
            if cells and issue(op.build,side,kind,cells[0]):break
        # Repair a nearby damaged unit if affordable; never auto-spend in assist mode.
        for mechanic in owned():
            if used>=budget or op.credits[side]<REPAIR_COST:break
            if mechanic.kind!='harvester' or mechanic.ready>op.tick or mechanic.repair_ready>op.tick:continue
            targets=[e for e in owned() if e.id!=mechanic.id and e.kind in UNITS and
                     e.hp<UNITS[e.kind][1] and op._distance(e.pos,mechanic.pos)<=REPAIR_RANGE]
            if targets:
                unit=min(targets,key=lambda e:(e.hp/UNITS[e.kind][1],e.id))
                issue(op.repair,side,mechanic.id,unit.id)
        for factory in owned():
            if used>=budget:break
            if factory.kind!='factory' or not op.powered(side) or op.queues.get(factory.id):continue
            queued={q[0] for f,queue in op.queues.items() if f in op.entities and op.entities[f].side==side for q in queue}
            if not any(e.kind=='harvester' for e in owned()) and 'harvester' not in queued:
                if 'harvester' not in queued:issue(op.train,side,factory.id,'harvester')
            else:
                kind=next((k for k in ('warden','rover','scout') if op.credits[side]>=UNITS[k][0]),None)
                if kind:issue(op.train,side,factory.id,kind)
    # Use only visible enemy identities. Existing player orders are retained in
    # assist; auto can redirect a moving combat unit to a newly visible threat.
    visible=op.visible(side)
    enemies=[e for e in op.entities.values() if e.side!=side and e.id in visible]
    occupied={e.pos for e in op.entities.values() if e.id in visible}
    reserved={e.order[1] for e in owned() if e.order and e.order[0]=='move'}
    objective_cells=sorted({op.objective,*op._neighbors(op.objective)},key=lambda p:(op._distance(p,op.objective),p))
    for unit in owned():
        if used>=budget:break
        if unit.kind not in UNITS:continue
        if unit.kind=='harvester':
            if unit.order is None:
                deposits=[p for p,remaining in op.deposits.items() if remaining>0]
                if deposits:issue(op.command,side,unit.id,'harvest',min(deposits,key=lambda p:(op._distance(p,unit.pos),p)))
            continue
        if not UNITS[unit.kind][3]:continue
        if unit.order is not None:
            if mode=='assist' or unit.order[0]!='move' or not enemies:continue
        if enemies:
            target=min(enemies,key=lambda e:(op._distance(unit.pos,e.pos),e.id))
            issue(op.command,side,unit.id,'attack',target.id)
        elif op._distance(unit.pos,op.objective)>1:
            goals=[p for p in objective_cells if op._inside(p) and p not in op.blocked and p not in occupied and p not in reserved]
            if goals:
                goal=min(goals,key=lambda p:(op._distance(unit.pos,p),p))
                if issue(op.command,side,unit.id,'move',goal):reserved.add(goal)
    return used
