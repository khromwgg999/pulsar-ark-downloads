"""Cargo-era plans over own assets, visible opponents and opt-in recon memory.

A production plan is an intention, not a second wallet or prepaid purchase.
Only Operation.build/train/command/repair may spend credits or issue orders.
Both sides use this controller. No damage, speed, price or resource bonus is
granted to an automated side; only the trusted scheduler can advance time.
"""
from collections import Counter, deque
from types import SimpleNamespace

from .planetary_operations import UNITS, BUILDINGS, REPAIR_COST, REPAIR_RANGE
from .planetary_tactics import visible_distances, approach_distance
from . import rts_rules, planetary_layout, planetary_factions


PLAN_REASONS=('economy_recovery','initial_defense','counter_armor',
              'siege_support','combined_arms')
ARMY_WEIGHTS={'scout':2,'rover':2,'warden':1}


def _owned(op,side):
    return sorted((e for e in op.entities.values() if e.side==side),
                  key=lambda e:_entity_key(op,side,e))


def _point_key(op,side,pos,kind=None):
    """Use the deployment's frame only for new battles, never side spelling."""
    return (planetary_layout.local_key(op,side,pos,kind)
            if op.ruleset>=rts_rules.TRAFFIC_VERSION else pos)


def _entity_key(op,side,entity):
    # Distinct non-overlapping footprints make this key unique without an ID.
    # It consequently survives a renamed side or a different birth serial.
    return ((_point_key(op,side,entity.pos,entity.kind),entity.kind)
            if op.ruleset>=rts_rules.TRAFFIC_VERSION else entity.id)


def _objective_zone(op):
    return (set(planetary_layout.zone_cells(op)) if op.ruleset>=rts_rules.TRAFFIC_VERSION
            else {op.objective,*op._neighbors(op.objective)})


def _on_objective(op,pos):
    return (planetary_layout.in_capture_zone(op,pos) if op.ruleset>=rts_rules.TRAFFIC_VERSION
            else op._distance(pos,op.objective)<=1)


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
    weights=planetary_factions.army_weights(op,side)
    kind=min(order,key=lambda key:(counts[key]/weights[key],order.index(key)))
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
    if (current and op.credits[side]<op.unit_values(side,current['unit'])[0]
            and not any(value>0 for value in op.deposits.values())
            and not any(e.cargo>0 for e in _owned(op,side) if e.kind=='harvester')):
        candidates=[kind for kind in ARMY_WEIGHTS if op.unit_values(side,kind)[0]<=op.credits[side]]
        if not candidates:
            op.production_plans.pop(side,None)
            return None
        kind=max(candidates,key=lambda key:(op.unit_values(side,key)[0],key))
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
    if not miners or all(e.hp<=sum(op.attack_damage(t,e.kind) for t in threats
                                 if op._distance(e.pos,t.pos)<=op.unit_values(t.side,t.kind)[2])
                         for e in miners):
        return op.unit_values(side,'harvester')[0]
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


def _known_static(op,side,visible):
    """Only known buildings are permanent planning obstacles, never hidden units."""
    from . import planetary_spatial as spatial
    buildings=[e for e in op.entities.values()
               if (e.side==side or e.id in visible) and e.kind in BUILDINGS]
    blocked=set(op.blocked)
    for building in buildings:blocked.update(spatial.cells(op,building))
    return buildings,blocked


def _regions(op,blocked):
    """Connected walkable components of the small known static grid."""
    if op.ruleset>=rts_rules.WORLD_VERSION:
        return _world_regions(op.size,blocked)
    regions={};serial=0
    for x in range(op.size):
        for y in range(op.size):
            start=x,y
            if start in blocked or start in regions:continue
            serial+=1;regions[start]=serial;queue=deque([start])
            while queue:
                for pos in op._neighbors(queue.popleft()):
                    if op._inside(pos) and pos not in blocked and pos not in regions:
                        regions[pos]=serial;queue.append(pos)
    return regions


def _world_regions(size,blocked):
    """Label current known components without per-cell public API checks."""
    from .planetary_tactics import _world_neighbors
    neighbors=_world_neighbors(size)
    labels=[0]*(size*size)
    for x,y in blocked:labels[y*size+x]=-1
    serial=0
    # Preserve the historical component numbering as well as connectivity.
    for x in range(size):
        for y in range(size):
            start=y*size+x
            if labels[start]:continue
            serial+=1;labels[start]=serial;queue=[start]
            for current in queue:
                for neighbor in neighbors[current]:
                    if not labels[neighbor]:
                        labels[neighbor]=serial;queue.append(neighbor)
    return {(index%size,index//size):label for index,label in enumerate(labels) if label>0}


def _base_routes_open(op,side,buildings,blocked,candidate):
    """Keep one usable outside component for the base, ore and objective.

    This is a placement heuristic, not a hidden-authority path query. Mobile
    occupants are deliberately excluded: a temporary traffic jam must not be
    mistaken for a permanent wall when choosing a new building footprint.
    """
    from . import planetary_spatial as spatial
    regions=_regions(op,blocked|set(spatial.cells(op,candidate)))
    viable={regions[pos] for pos in _objective_zone(op) if pos in regions}
    ore=[pos for pos,value in op.deposits.items() if value>0]
    if ore:
        viable&={regions[cell] for pos in ore for cell in (pos,*op._neighbors(pos))
                  if cell in regions}
    services=[e for e in buildings if e.side==side and e.kind in ('hq','factory','refinery')]
    if candidate.kind in ('factory','refinery'):services.append(candidate)
    for service in services:
        viable&={regions[pos] for pos in spatial.perimeter(op,service)
                  if pos in regions and pos not in op.deposits}
        if not viable:return False
    return bool(viable)


def _spatial_build_cells(op,side,visible,kind):
    if op.ruleset>=rts_rules.WORLD_VERSION:
        return _world_build_cells(op,side,visible,kind)
    from . import planetary_spatial as spatial
    buildings,blocked=_known_static(op,side,visible)
    width,height=spatial.dimensions(op,kind)
    cells=[]
    for x in range(op.size-width+1):
        for y in range(op.size-height+1):
            pos=x,y
            if not spatial.buildable(op,side,kind,pos,known=True):continue
            candidate=SimpleNamespace(kind=kind,pos=pos,side=side)
            if _base_routes_open(op,side,buildings,blocked,candidate):cells.append(pos)
    if op.ruleset>=rts_rules.TRAFFIC_VERSION:
        home=SimpleNamespace(kind='hq',pos=op.starts[side])
        return sorted(cells,key=lambda p:(spatial.distance(
            op,home,SimpleNamespace(kind=kind,pos=p)),_point_key(op,side,p,kind)))
    return sorted(cells,key=lambda p:(op._distance(p,op.starts[side]),p))


def _world_build_cells(op,side,visible,kind):
    """Rank local v10 anchors first; validate routes only as a caller needs them.

    Every legal anchor has a footprint cell within two cardinal steps of a
    completed own building. Expanding each complete footprint by that radius
    and the proposed dimensions is therefore a conservative local superset.
    The ordinary buildable check still decides geometry and local exit safety;
    build() remains the final authoritative and paid command.
    """
    from . import planetary_spatial as spatial
    buildings,blocked=_known_static(op,side,visible)
    width,height=spatial.dimensions(op,kind)
    candidates=set()
    for building in buildings:
        if building.side!=side or building.ready>op.tick:continue
        bx,by=building.pos
        bw,bh=spatial.dimensions(op,building.kind)
        for x in range(max(0,bx-width-1),min(op.size-width,bx+bw+1)+1):
            for y in range(max(0,by-height-1),min(op.size-height,by+bh+1)+1):
                candidates.add((x,y))
    home=SimpleNamespace(kind='hq',pos=op.starts[side])
    ranked=sorted(candidates,key=lambda p:(spatial.distance(
        op,home,SimpleNamespace(kind=kind,pos=p)),_point_key(op,side,p,kind)))
    for pos in ranked:
        if not spatial.buildable(op,side,kind,pos,known=True):continue
        candidate=SimpleNamespace(kind=kind,pos=pos,side=side)
        if _base_routes_open(op,side,buildings,blocked,candidate):yield pos


def _build_cells(op,side,visible,kind=None):
    if op.ruleset>=5:return _spatial_build_cells(op,side,visible,kind)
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


def _set_factory_rallies(op,side,visible,issue):
    """Clear new production away from exits through an ordinary paid-budget order."""
    from . import planetary_spatial as spatial
    factories=[factory for factory in _owned(op,side) if factory.kind=='factory'
               and factory.ready<=op.tick and factory.id not in op.rally_points]
    if not factories:return
    _,blocked=_known_static(op,side,visible)
    regions=_regions(op,blocked)
    occupied=spatial.known_occupied(op,side)
    objective_regions={regions[p] for p in _objective_zone(op) if p in regions}
    for factory in factories:
        exits={regions[p] for p in spatial.perimeter(op,factory) if p in regions and p not in op.deposits}
        connected=exits&objective_regions
        if op.ruleset>=rts_rules.WORLD_VERSION:
            x,y=factory.pos;width,height=spatial.dimensions(op,factory.kind)
            nearby=((px,py) for px in range(max(0,x-3),min(op.size,x+width+3))
                    for py in range(max(0,y-3),min(op.size,y+height+3)))
            candidates=[p for p in nearby if regions.get(p) in connected
                        and p not in occupied and p not in op.deposits
                        and 2<=spatial.distance(op,factory,p)<=3]
        else:
            candidates=[p for p,region in regions.items() if region in connected
                        and p not in occupied and p not in op.deposits
                        and 2<=spatial.distance(op,factory,p)<=3]
        if candidates:
            goal=min(candidates,key=lambda p:(
                planetary_layout.distance_to_objective(op,p) if op.ruleset>=rts_rules.TRAFFIC_VERSION
                else op._distance(p,op.objective),
                spatial.distance(op,factory,p),_point_key(op,side,p)))
            issue(op.command,side,factory.id,'rally',goal)


def _recon_assignment(op,side,own,visible,enemies):
    """One spare scout checks an observed position while the point is guarded.

    The remembered record is the entire target: never dereference its ID in
    the authoritative entity table. Any visible opponent takes priority, as
    does an unguarded capture zone. Existing useful patrols keep their order
    and traffic priority; new patrols use only idle or stationary spare scouts.
    """
    if op.ruleset<rts_rules.RECON_VERSION or enemies:
        return None
    if not any(e.kind in UNITS and UNITS[e.kind][3] and e.hp>0
               and _on_objective(op,e.pos) for e in own):
        return None
    from .planetary_recon import contacts
    remembered=contacts(op,side)
    if not remembered:
        return None
    scouts=[e for e in own if e.kind=='scout' and e.hp>0
            and not _on_objective(op,e.pos)
            and (e.order is None or e.order==('hold',e.pos)
                 or e.order[0]=='investigate')]
    routes={e.id:visible_distances(op,e,visible) for e in scouts}
    positions={tuple(contact['pos']) for contact in remembered}
    for scout in scouts:
        if (scout.order is not None and scout.order[0]=='investigate'
                and scout.order[1] in positions and scout.order[1] in routes[scout.id]):
            return scout.id,scout.order[1]
    choices=[]
    for scout in scouts:
        # A stale patrol is left to ordinary objective tactics instead of
        # jumping between unrelated remembered targets every simulation tick.
        if scout.order is not None and scout.order[0]=='investigate':
            continue
        for contact in remembered:
            goal=tuple(contact['pos'])
            distance=routes[scout.id].get(goal)
            if distance is not None and distance>0:
                choices.append((-contact['last_seen_tick'],distance,
                                _point_key(op,side,goal),_entity_key(op,side,scout),
                                scout.id,goal))
    if not choices:
        return None
    chosen=min(choices)
    return chosen[-2],chosen[-1]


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
                and op.credits[side]>=op.building_values(side,infrastructure)[0]+reserve):
            for pos in _build_cells(op,side,visible,infrastructure):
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
                        or op.credits[side]<op.unit_values(side,kind)[0]+reserve_for_purchase):continue
                if issue(op.train,side,factory.id,kind):
                    op.production_plans.pop(side,None)
                    break  # One planned purchase per tick; count this queue next time.
        if op.ruleset>=5 and used<budget:
            _set_factory_rallies(op,side,visible,issue)
        # Repairs may use only money beyond the next infrastructure/unit goal
        # and economic replacement. Earmarking never changes the actual wallet.
        infrastructure=_infrastructure(op,side)
        next_kind=(op.production_plans.get(side) or {'unit':_desired(op,side,enemies)[0]})['unit']
        protected=op.unit_values(side,next_kind)[0]+(0 if next_kind=='harvester' else reserve)
        if infrastructure:protected+=op.building_values(side,infrastructure)[0]
        for mechanic in _owned(op,side):
            if used>=budget or op.credits[side]<REPAIR_COST+protected:break
            if mechanic.kind!='harvester' or mechanic.ready>op.tick or mechanic.repair_ready>op.tick:continue
            targets=[e for e in _owned(op,side) if e.id!=mechanic.id and e.kind in UNITS
                     and e.hp<op.unit_values(e.side,e.kind)[1] and op._distance(e.pos,mechanic.pos)<=REPAIR_RANGE]
            if targets:
                target=min(targets,key=lambda e:(e.hp/op.unit_values(e.side,e.kind)[1],_entity_key(op,side,e)))
                issue(op.repair,side,mechanic.id,target.id)

    visible,enemies=visible_enemies()
    if op.ruleset>=5:
        from . import planetary_spatial as spatial
        occupied=spatial.known_occupied(op,side)
    else:
        occupied={e.pos for e in op.entities.values() if e.id in visible}
    own=_owned(op,side)
    tactical=op.ruleset>=4
    reserved_orders=('move','attack_move','hold') if tactical else ('move',)
    if op.ruleset>=rts_rules.RECON_VERSION:
        reserved_orders+=('investigate',)
    reservations={e.id:e.order[1] for e in own if e.order and e.order[0] in reserved_orders}
    objective_cells=_objective_zone(op)
    contest_center=(mode=='auto' and any(e.kind in UNITS and UNITS[e.kind][3]
                    and _on_objective(op,e.pos) for e in enemies))
    recon=(_recon_assignment(op,side,own,visible,enemies)
           if mode=='auto' else None)
    distance_fields={}
    for unit in own:
        if used>=budget:break
        if unit.kind not in UNITS or (mode=='assist' and unit.order is not None):continue
        def path(target,reach=0):
            if unit.id not in distance_fields:
                distance_fields[unit.id]=visible_distances(op,unit,visible)
            return approach_distance(distance_fields[unit.id],target,reach)
        def entity_path(target,reach=0):
            if op.ruleset<5:return path(target.pos,reach)
            routes=[path(pos,reach) for pos in spatial.cells(op,target)]
            return min((distance for distance in routes if distance is not None),default=None)
        def target_distance(target):
            return spatial.distance(op,unit,target) if op.ruleset>=5 else op._distance(unit.pos,target.pos)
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
                refineries=[(entity_path(e,1),e.id) for e in own
                            if e.kind=='refinery' and e.ready<=op.tick]
                refineries=[(distance,uid) for distance,uid in refineries if distance is not None]
                if refineries:
                    target=min(refineries,key=lambda item:(item[0],_entity_key(op,side,op.entities[item[1]])))[1]
                    if issue(op.command,side,unit.id,'return',target):reservations.pop(unit.id,None)
                continue
            deposits=[(path(pos,1),pos) for pos,value in op.deposits.items() if value>0]
            deposits=[(distance,pos) for distance,pos in deposits if distance is not None]
            if deposits:
                target=min(deposits,key=lambda item:(item[0],_point_key(op,side,item[1])))[1]
                if issue(op.command,side,unit.id,'harvest',target):reservations.pop(unit.id,None)
            else:hold_if_stale()
            continue
        if not UNITS[unit.kind][3]:continue
        if recon is not None and unit.id==recon[0]:
            goal=recon[1]
            if (unit.order==('investigate',goal)
                    or issue(op.command,side,unit.id,'investigate',goal)):
                reservations[unit.id]=goal
                continue
        if tactical and mode=='auto':
            from .rts_objective_strategy import guard_objective
            guard_objective(op,side,unit,path,occupied,reservations,issue,contest_center)
            continue
        if contest_center and not _on_objective(op,unit.pos):
            reserved={pos for uid,pos in reservations.items() if uid!=unit.id}
            goals=[(path(pos),pos) for pos in objective_cells if op._inside(pos)
                   and pos not in op.blocked and pos not in occupied and pos not in reserved]
            goals=[(distance,pos) for distance,pos in goals if distance is not None]
            if goals:
                target=min(goals,key=lambda item:(item[0],_point_key(op,side,item[1])))[1]
                if unit.order!=('move',target):
                    if issue(op.command,side,unit.id,'move',target):reservations[unit.id]=target
                continue
        if unit.order is not None:
            kind,target=unit.order
            if kind=='move' and not enemies and path(target) is not None:continue
            if kind=='attack':
                enemy=next((e for e in enemies if e.id==target),None)
                if enemy is None or entity_path(enemy,op.unit_values(side,unit.kind)[2]) is not None:continue
        targets=[(entity_path(e,op.unit_values(side,unit.kind)[2]),target_distance(e),e.id) for e in enemies]
        targets=[target for target in targets if target[0] is not None]
        if targets:
            target=min(targets,key=lambda item:(item[0],item[1],_entity_key(op,side,op.entities[item[2]])))[2]
            if issue(op.command,side,unit.id,'attack',target):reservations.pop(unit.id,None)
        elif not _on_objective(op,unit.pos):
            reserved={pos for uid,pos in reservations.items() if uid!=unit.id}
            goals=[(path(pos),pos) for pos in objective_cells if op._inside(pos)
                   and pos not in op.blocked and pos not in occupied and pos not in reserved]
            goals=[(distance,pos) for distance,pos in goals if distance is not None]
            if goals:
                target=min(goals,key=lambda item:(item[0],_point_key(op,side,item[1])))[1]
                if issue(op.command,side,unit.id,'move',target):reservations[unit.id]=target
            else:hold_if_stale()
        else:hold_if_stale()
    return used
