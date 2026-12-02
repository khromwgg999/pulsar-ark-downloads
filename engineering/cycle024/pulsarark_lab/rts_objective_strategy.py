"""Ruleset-4 objective orders using only ordinary commands and known routes.

The controller keeps a unit on the capture point instead of pursuing a decoy.
Arriving units keep an attainable reserved attack-move goal, except an ordinary
move enters the zone to contest a visible defender. When all capture cells are
unavailable, units approach a free supporting cell within their own weapon
range of the point. Only the combat simulation acquires firing targets.
"""
from collections import deque

from .planetary_operations import UNITS
from . import rts_rules, planetary_layout


def _engage_inside_zone(op, side, unit, zone, reservations, issue):
    """Close an observed defender's weapon gap without leaving the zone.

    V6's wider zone can contain two armed holders outside each other's range.
    Search only its at most twelve cells, then issue a one-cell Move. A global
    path to a distant zone cell could leave the zone to bypass a building.
    Friendly movement dependencies remain the traffic resolver's authority.
    """
    from . import planetary_spatial as spatial, planetary_movement as movement
    known=op.visible(side)
    enemies=[e for e in op.entities.values() if e.side!=side and e.id in known and e.hp>0]
    reach=op.unit_values(unit.side,unit.kind)[2]
    # Hold while a visible target is in range, even during weapon cooldown;
    # changing an order must not create movement oscillation between shots.
    if any(spatial.distance(op,unit,e)<=reach for e in enemies):return False
    defenders=[e for e in enemies if e.kind in UNITS and UNITS[e.kind][3]
               and planetary_layout.in_capture_zone(op,e.pos)]
    if not defenders:return False
    def separation(pos):return min(spatial.distance(op,pos,e) for e in defenders)
    current=separation(unit.pos)
    reserved={pos for uid,pos in reservations.items() if uid!=unit.id}
    blocked=movement.planning_occupied(op,unit,known)|reserved
    available=zone-blocked|{unit.pos}
    distances={unit.pos:0};first_steps={};queue=deque([unit.pos])
    while queue:
        pos=queue.popleft()
        # Prefer the zone interior on equal-length routes. Choosing only a
        # side-local outer edge can make two opposing holders exchange rows
        # forever while their actual separation stays unchanged.
        for neighbor in sorted(op._neighbors(pos),key=lambda p:(
                planetary_layout.distance_to_objective(op,p),planetary_layout.local_key(op,side,p))):
            if neighbor not in available or neighbor in distances:continue
            distances[neighbor]=distances[pos]+1
            first_steps[neighbor]=neighbor if pos==unit.pos else first_steps[pos]
            queue.append(neighbor)
    goals=[pos for pos in first_steps if separation(pos)<current]
    useful_first_steps={first_steps[pos] for pos in goals}
    if unit.order is not None and unit.order[0]=='move':
        target=unit.order[1]
        # Keep a pending adjacent useful step through a temporarily cooling
        # moving friend. This is an intention, never permission to push it.
        waiting_for_friend=(target in zone and target not in reserved and target not in op.blocked
                            and op._distance(unit.pos,target)==1 and separation(target)<current
                            and any(e.side==side and e.kind in UNITS and e.pos==target
                                    and e.order and e.order[0] in ('move','attack_move')
                                    and e.pos!=e.order[1] for e in op.entities.values()))
        if target in useful_first_steps or waiting_for_friend:
            reservations[unit.id]=target
            return True
    if not goals:return False
    destination=min(goals,key=lambda pos:(max(0,separation(pos)-reach),distances[pos],
                                         planetary_layout.distance_to_objective(op,pos),
                                         planetary_layout.local_key(op,side,pos)))
    step=first_steps[destination]
    if issue(op.command,side,unit.id,'move',step):reservations[unit.id]=step
    return True


def guard_objective(op, side, unit, path, occupied, reservations, issue, contest_center):
    """Choose at most one command; shared ``issue`` owns the remaining budget."""
    def hold():
        if unit.order==('hold',unit.pos):
            reservations[unit.id]=unit.pos
        elif issue(op.command,side,unit.id,'hold',None):
            reservations[unit.id]=unit.pos

    modern=op.ruleset>=rts_rules.TRAFFIC_VERSION
    zone=(set(planetary_layout.zone_cells(op)) if modern
          else {op.objective,*op._neighbors(op.objective)})
    if (planetary_layout.in_capture_zone(op,unit.pos) if modern
            else op._distance(unit.pos,op.objective)<=1):
        if modern and contest_center and _engage_inside_zone(op,side,unit,zone,reservations,issue):
            return
        hold()
        return

    reserved={pos for uid,pos in reservations.items() if uid!=unit.id}

    def candidates(cells):
        available=[]
        for pos in cells:
            if (not op._inside(pos) or pos in op.blocked or pos in reserved
                    or (pos in occupied and pos!=unit.pos)):
                continue
            distance=path(pos)
            if distance is not None:
                available.append((distance,pos))
        return available

    goals=candidates(zone)
    # Ranged attack-move can otherwise stop outside the capture radius while
    # a visible defender wins. Contest a free point using an ordinary move;
    # once inside, hold and the combat phase handles firing without pursuit.
    travel='move' if goals and contest_center else 'attack_move'
    if not goals:
        # Supporting units do not displace occupied/reserved capture cells.
        # Reevaluate every call: a newly free point takes priority immediately.
        reach=op.unit_values(unit.side,unit.kind)[2]
        if modern:
            support={(x+dx,y+dy) for x,y in planetary_layout.objective_cells(op)
                     for dx in range(-reach,reach+1)
                     for dy in range(-reach+abs(dx),reach-abs(dx)+1)}-zone
        else:
            x,y=op.objective
            support={(x+dx,y+dy) for dx in range(-reach,reach+1)
                     for dy in range(-reach+abs(dx),reach-abs(dx)+1)
                     if abs(dx)+abs(dy)>1}
        goals=candidates(support)
    if not goals:
        hold()
        return

    # Keep an existing useful approach, even when another goal becomes a
    # little closer. Replan only when its mode or known eligibility changes.
    possible={pos for _,pos in goals}
    if (unit.order is not None and unit.order[0]==travel
            and unit.order[1] in possible):
        reservations[unit.id]=unit.order[1]
        return
    goal=min(goals,key=lambda item:(item[0],planetary_layout.local_key(op,side,item[1])))[1] if modern else min(goals)[1]
    if goal==unit.pos:
        hold()
    elif issue(op.command,side,unit.id,travel,goal):
        reservations[unit.id]=goal
