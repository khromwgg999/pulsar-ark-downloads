"""Small mobile RTS selection groups. All-or-nothing orders, bounded planning.
Distinct movement slots avoid a shared destination, not a full crowd solver.
"""
from collections import deque
from .planetary_operations import UNITS
from . import rts_rules, planetary_layout

MAX_GROUP = 8


def normalize_units(units):
    if not isinstance(units,(list,tuple)) or not 1<=len(units)<=MAX_GROUP:raise ValueError('invalid group size')
    if any(not isinstance(u,str) or not u.strip() or len(u)>128 for u in units) or len(set(units))!=len(units):raise ValueError('invalid group membership')
    return tuple(sorted(units))


def apply(op,side,units,kind,target):
    ids=normalize_units(units);members=[op._own(side,u) for u in ids]
    if any(e.kind not in UNITS for e in members):raise ValueError('group contains immobile entity')
    if op.ruleset>=rts_rules.TRAFFIC_VERSION:
        members.sort(key=lambda e:planetary_layout.local_key(op,side,e.pos))
    if kind=='attack':
        enemy=op.entities.get(target) if isinstance(target,str) else None
        if not enemy or enemy.side==side or enemy.id not in op.visible(side) or any(not UNITS[e.kind][3] for e in members):raise ValueError('invalid group attack')
        orders=[('attack',target)]*len(members)
    elif kind in ('stop','hold') and op.ruleset>=rts_rules.TACTICAL_VERSION:
        if target is not None:raise ValueError('stationary orders do not accept a target')
        orders=[(kind,None)]*len(members)
    elif (kind=='move' or (kind=='attack_move' and op.ruleset>=rts_rules.TACTICAL_VERSION)
          or (kind=='investigate' and op.ruleset>=rts_rules.RECON_VERSION)):
        if kind in ('attack_move','investigate') and any(not UNITS[e.kind][3] for e in members):
            raise ValueError('armed group members required')
        if not op._inside(target) or target in op.blocked:raise ValueError('invalid formation target')
        # Planning uses public terrain and currently visible entities only.
        # Never reject a destination based on an unseen enemy's position.
        visible=op.visible(side)
        if op.ruleset>=5:
            from .planetary_spatial import cells
            blocked=set(op.blocked)|{p for e in op.entities.values()
                                    if e.id not in ids and e.id in visible for p in cells(op,e)}
        else:
            blocked=set(op.blocked)|{e.pos for e in op.entities.values() if e.id not in ids and e.id in visible}
        if target in blocked:raise ValueError('formation target occupied')
        reachable={target};q=deque([target])
        while q:
            for n in op._neighbors(q.popleft()):
                if op._inside(n) and n not in blocked and n not in reachable:reachable.add(n);q.append(n)
        if any(e.pos not in reachable for e in members):raise ValueError('formation target unreachable')
        cells=sorted(reachable,key=lambda p:(op._distance(p,target),planetary_layout.local_key(op,side,p)))[:len(members)]
        if len(cells)<len(members):raise ValueError('formation too small')
        orders=[]
        for e in members:
            p=min(cells,key=lambda p:(op._distance(e.pos,p),planetary_layout.local_key(op,side,p)));cells.remove(p);orders.append((kind,p))
    else:raise ValueError('unknown group command')
    # Every member and target is validated before any mutation. The v4 path
    # uses the same command transitions as individual orders, including cargo
    # interruption; legacy group checkpoint semantics remain unchanged.
    for e,order in zip(members,orders):
        if op.ruleset>=rts_rules.TACTICAL_VERSION:op.command(side,e.id,*order)
        else:e.order=order
    return len(members)
