"""Small mobile RTS selection groups. All-or-nothing orders, bounded planning.
Distinct movement slots avoid a shared destination, not a full crowd solver.
"""
from collections import deque
from .planetary_operations import UNITS

MAX_GROUP = 8


def normalize_units(units):
    if not isinstance(units,(list,tuple)) or not 1<=len(units)<=MAX_GROUP:raise ValueError('invalid group size')
    if any(not isinstance(u,str) or not u.strip() or len(u)>128 for u in units) or len(set(units))!=len(units):raise ValueError('invalid group membership')
    return tuple(sorted(units))


def apply(op,side,units,kind,target):
    ids=normalize_units(units);members=[op._own(side,u) for u in ids]
    if any(e.kind not in UNITS for e in members):raise ValueError('group contains immobile entity')
    if kind=='attack':
        enemy=op.entities.get(target) if isinstance(target,str) else None
        if not enemy or enemy.side==side or enemy.id not in op.visible(side) or any(not UNITS[e.kind][3] for e in members):raise ValueError('invalid group attack')
        orders=[('attack',target)]*len(members)
    elif kind=='move':
        if not op._inside(target) or target in op.blocked:raise ValueError('invalid formation target')
        # Planning uses public terrain and currently visible entities only.
        # Never reject a destination based on an unseen enemy's position.
        visible=op.visible(side)
        blocked=set(op.blocked)|{e.pos for e in op.entities.values() if e.id not in ids and e.id in visible}
        if target in blocked:raise ValueError('formation target occupied')
        reachable={target};q=deque([target])
        while q:
            for n in op._neighbors(q.popleft()):
                if op._inside(n) and n not in blocked and n not in reachable:reachable.add(n);q.append(n)
        if any(e.pos not in reachable for e in members):raise ValueError('formation target unreachable')
        cells=sorted(reachable,key=lambda p:(op._distance(p,target),p))[:len(members)]
        if len(cells)<len(members):raise ValueError('formation too small')
        orders=[]
        for e in members:
            p=min(cells,key=lambda p:(op._distance(e.pos,p),p));cells.remove(p);orders.append(('move',p))
    else:raise ValueError('unknown group command')
    for e,order in zip(members,orders):e.order=order
    return len(members)
