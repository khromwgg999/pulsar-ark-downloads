"""Deterministic 2-side planetary RTS lab; fictional game rules, trusted tick loop.
Build orders, energy, finite deposits, unit production, fog and capture. No network
transport, live PvP or meta-game rewards in this module. A client cannot tick it.
"""
from collections import deque
from dataclasses import dataclass

SIDES=('human','android')
REPAIR_COST=12
REPAIR_AMOUNT=24
REPAIR_RANGE=2
REPAIR_COOLDOWN=6
# cost, hp, range, damage, cooldown, sight, construction ticks
UNITS={'scout':(30,60,2,8,2,6,2), 'rover':(55,120,3,18,3,4,3), 'harvester':(35,90,0,0,1,3,2), 'warden':(80,180,4,26,4,4,4)}
# cost, hp, power supply, power draw
BUILDINGS={'hq':(0,350,10,0),'generator':(40,100,15,0),'refinery':(60,150,0,5),'factory':(85,180,0,8)}

@dataclass
class Entity:
    id: str
    side: str
    kind: str
    pos: tuple[int,int]
    hp: int
    ready: int=0
    order: tuple|None=None
    repair_ready: int=0

class Operation:
    def __init__(self,size=24,blocked=()):
        if type(size) is not int or not 12<=size<=64: raise ValueError('invalid map')
        self.size=size; self.blocked=frozenset(blocked);self.tick=0
        self.entities={};self.credits={s:260 for s in SIDES};self.queues={};self.winner=None
        self.control=None;self.capture={s:0 for s in SIDES};self.objective=(size//2,size//2)
        self.deposits={(3,3):180,(size-4,size-4):180,(size//2-2,size//2):100}
        self.starts={'human':(1,1),'android':(size-2,size-2)};self._serial=0
        if any(not self._inside(p) for p in self.blocked) or self.blocked.intersection(set(self.starts.values())|set(self.deposits)|{self.objective}):
            raise ValueError('invalid terrain')
        for side in SIDES:self._add(side,'hq',self.starts[side])
    def _inside(self,p):return isinstance(p,tuple) and len(p)==2 and all(type(v) is int and 0<=v<self.size for v in p)
    @staticmethod
    def _distance(a,b):return abs(a[0]-b[0])+abs(a[1]-b[1])
    def _neighbors(self,p):
        x,y=p;return ((x+1,y),(x-1,y),(x,y+1),(x,y-1))
    def _free(self,p):return self._inside(p) and p not in self.blocked and not any(e.pos==p for e in self.entities.values())
    def _add(self,side,kind,pos):
        self._serial+=1;uid=f'{side}-{self._serial}'
        e=Entity(uid,side,kind,pos,BUILDINGS[kind][1] if kind in BUILDINGS else UNITS[kind][1],self.tick+1)
        self.entities[uid]=e;return uid
    def _active(self,side):
        if self.winner is not None or side not in SIDES:raise ValueError('operation not active')
    def _own(self,side,uid):
        self._active(side);e=self.entities.get(uid)
        if not e or e.side!=side:raise ValueError('entity not controlled')
        return e
    def energy(self,side):
        own=[e for e in self.entities.values() if e.side==side and e.kind in BUILDINGS]
        return sum(BUILDINGS[e.kind][2] for e in own),sum(BUILDINGS[e.kind][3] for e in own)
    def powered(self,side):
        supply,draw=self.energy(side);return supply>=draw
    def build(self,side,kind,pos):
        self._active(side)
        if kind not in BUILDINGS or kind=='hq' or not self._free(pos) or pos in self.deposits or pos==self.objective:raise ValueError('invalid build')
        if not any(e.side==side and e.kind in BUILDINGS and self._distance(e.pos,pos)<=2 for e in self.entities.values()):raise ValueError('outside construction radius')
        cost=BUILDINGS[kind][0]
        if len(self.entities)+sum(len(q) for q in self.queues.values())>=256 or self.credits[side]<cost:raise ValueError('insufficient budget')
        self.credits[side]-=cost;return self._add(side,kind,pos)
    def train(self,side,factory,kind):
        e=self._own(side,factory)
        if e.kind!='factory' or kind not in UNITS or not self.powered(side):raise ValueError('production unavailable')
        q=self.queues.setdefault(factory,[])
        if len(q)>=4 or len(self.entities)+sum(len(v) for v in self.queues.values())>=256 or self.credits[side]<UNITS[kind][0]:raise ValueError('production budget')
        self.credits[side]-=UNITS[kind][0];q.append([kind,UNITS[kind][6]])
    def visible(self,side):
        if side not in SIDES:raise ValueError('unknown side')
        own=[e for e in self.entities.values() if e.side==side]
        return frozenset(e.id for e in self.entities.values() if e.side==side or any(self._distance(a.pos,e.pos)<=(UNITS[a.kind][5] if a.kind in UNITS else 4) for a in own))
    def view(self,side):
        ids=self.visible(side)
        return {'tick':self.tick,'side':side,'credits':self.credits[side],'energy':self.energy(side),'objective':self.objective,
                'control':self.control,'winner':self.winner,'entities':[{ 'id':e.id,'side':e.side,'kind':e.kind,'pos':e.pos,'hp':e.hp,'max_hp':(UNITS[e.kind] if e.kind in UNITS else BUILDINGS[e.kind])[1],**({'repair_ready':e.repair_ready} if e.side==side and e.kind=='harvester' else {})} for e in sorted(self.entities.values(),key=lambda x:x.id) if e.id in ids]}
    def command(self,side,uid,kind,target):
        e=self._own(side,uid)
        if e.kind not in UNITS:raise ValueError('not mobile')
        if kind=='repair':
            self.repair(side,uid,target);return
        if kind=='move':
            if not self._inside(target) or target in self.blocked:raise ValueError('invalid destination')
        elif kind=='attack':
            enemy=self.entities.get(target) if isinstance(target,str) else None
            if not enemy or enemy.side==side or target not in self.visible(side) or not UNITS[e.kind][3]:raise ValueError('invalid target')
        elif kind=='harvest':
            if e.kind!='harvester' or not self._inside(target) or target not in self.deposits:raise ValueError('invalid deposit')
        else:raise ValueError('unknown command')
        e.order=(kind,target)
    def repair(self,side,uid,target):
        """Instant limited field service. No enemy queries or damage/price from client."""
        mechanic=self._own(side,uid)
        if mechanic.kind!='harvester' or mechanic.ready>self.tick or mechanic.repair_ready>self.tick:
            raise ValueError('repair unavailable')
        if not isinstance(target,str) or target==uid:raise ValueError('invalid repair target')
        unit=self._own(side,target)
        if unit.kind not in UNITS or self._distance(mechanic.pos,unit.pos)>REPAIR_RANGE:
            raise ValueError('invalid repair target')
        if unit.hp>=UNITS[unit.kind][1]:raise ValueError('unit undamaged')
        if not self.powered(side) or self.credits[side]<REPAIR_COST:raise ValueError('repair requires resources and power')
        self.credits[side]-=REPAIR_COST
        unit.hp=min(UNITS[unit.kind][1],unit.hp+REPAIR_AMOUNT)
        mechanic.repair_ready=self.tick+REPAIR_COOLDOWN
        return unit.hp
    def _move_toward(self,e,goal,reach=0):
        # Shortest path on a small bounded grid; avoid occupied cells.
        if self._distance(e.pos,goal)<=reach:return
        occupied={a.pos for a in self.entities.values() if a.id!=e.id};occupied.update(self.blocked)
        seen={e.pos};q=deque([(e.pos,None)])
        while q:
            p,first=q.popleft()
            if self._distance(p,goal)<=reach:
                if first is not None:e.pos=first
                return
            for n in self._neighbors(p):
                if self._inside(n) and n not in seen and n not in occupied:
                    seen.add(n);q.append((n,first if first is not None else n))
    def step(self):
        if self.winner is not None:return
        self.tick+=1
        for uid,q in sorted(list(self.queues.items())):
            f=self.entities.get(uid)
            if not f:del self.queues[uid];continue
            if not q or not self.powered(f.side):continue
            if q[0][1]>0:q[0][1]-=1
            if q[0][1]==0:
                p=next((x for x in self._neighbors(f.pos) if self._free(x) and x not in self.deposits),None)
                if p is not None:self._add(f.side,q.pop(0)[0],p)
        for uid in sorted(tuple(self.entities)):
            e=self.entities.get(uid)
            if not e or e.kind not in UNITS or not e.order or e.ready>self.tick:continue
            kind,target=e.order
            if kind=='move':
                self._move_toward(e,target)
                if e.pos==target:e.order=None
            elif kind=='attack':
                enemy=self.entities.get(target)
                if not enemy or target not in self.visible(e.side):e.order=None;continue
                _,_,reach,damage,cooldown,_,_=UNITS[e.kind]
                if self._distance(e.pos,enemy.pos)<=reach:
                    enemy.hp-=damage;e.ready=self.tick+cooldown
                    if enemy.hp<=0:
                        del self.entities[enemy.id];self.queues.pop(enemy.id,None)
                        if enemy.kind=='hq':self.winner=e.side;return
                else:self._move_toward(e,enemy.pos,reach)
            elif kind=='harvest':
                if not any(f.side==e.side and f.kind=='refinery' for f in self.entities.values()) or not self.powered(e.side):continue
                if self.deposits[target]<=0:e.order=None;continue
                if self._distance(e.pos,target)>1:self._move_toward(e,target,1);continue
                amount=min(5,self.deposits[target]);self.deposits[target]-=amount;self.credits[e.side]+=amount
        sides={e.side for e in self.entities.values() if e.kind in UNITS and UNITS[e.kind][3] and self._distance(e.pos,self.objective)<=1}
        for side in SIDES:self.capture[side]=self.capture[side]+1 if sides=={side} else 0
        for side in SIDES:
            if self.capture[side]>=5:self.control=side
            if self.capture[side]>=15:self.winner=side
    def android_turn(self):
        """Trusted simple PvE controller, same prices, power and visibility."""
        side='android';self._active(side)
        own=[e for e in self.entities.values() if e.side==side]
        for kind in ('generator','refinery','factory'):
            if not any(e.kind==kind for e in own) and self.credits[side]>=BUILDINGS[kind][0]:
                cells=sorted({n for e in own if e.kind in BUILDINGS for n in self._neighbors(e.pos) if self._free(n) and n not in self.deposits and n!=self.objective})
                if cells:self.build(side,kind,cells[0]);return
        for f in own:
            if f.kind=='factory' and not self.queues.get(f.id) and self.powered(side):
                kind='harvester' if not any(x.kind=='harvester' for x in own) else 'scout'
                if self.credits[side]>=UNITS[kind][0] and len(self.entities)+sum(len(q) for q in self.queues.values())<256:self.train(side,f.id,kind)
        for e in own:
            if e.kind=='harvester' and not e.order:
                targets=[p for p,v in self.deposits.items() if v>0]
                if targets:self.command(side,e.id,'harvest',min(targets,key=lambda p:(self._distance(e.pos,p),p)))
            elif e.kind in UNITS and UNITS[e.kind][3] and not e.order:
                enemies=[v for v in self.entities.values() if v.side!=side and v.id in self.visible(side)]
                self.command(side,e.id,'attack',min(enemies,key=lambda v:(self._distance(e.pos,v.pos),v.id)).id) if enemies else self.command(side,e.id,'move',self.objective)
