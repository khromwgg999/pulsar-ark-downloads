"""Ruleset-4 objective orders using only ordinary commands and known routes.

The controller keeps a unit on the capture point instead of pursuing a decoy.
Arriving units keep an attainable reserved attack-move goal, except an ordinary
move enters the zone to contest a visible defender. When all capture cells are
unavailable, units approach a free supporting cell within their own weapon
range of the point. Only the combat simulation acquires firing targets.
"""
from .planetary_operations import UNITS


def guard_objective(op, side, unit, path, occupied, reservations, issue, contest_center):
    """Choose at most one command; shared ``issue`` owns the remaining budget."""
    def hold():
        if unit.order==('hold',unit.pos):
            reservations[unit.id]=unit.pos
        elif issue(op.command,side,unit.id,'hold',None):
            reservations[unit.id]=unit.pos

    if op._distance(unit.pos,op.objective)<=1:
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

    goals=candidates({op.objective,*op._neighbors(op.objective)})
    # Ranged attack-move can otherwise stop outside the capture radius while
    # a visible defender wins. Contest a free point using an ordinary move;
    # once inside, hold and the combat phase handles firing without pursuit.
    travel='move' if goals and contest_center else 'attack_move'
    if not goals:
        # Supporting units do not displace occupied/reserved capture cells.
        # Reevaluate every call: a newly free point takes priority immediately.
        reach=UNITS[unit.kind][2]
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
    goal=min(goals)[1]
    if goal==unit.pos:
        hold()
    elif issue(op.command,side,unit.id,travel,goal):
        reservations[unit.id]=goal
