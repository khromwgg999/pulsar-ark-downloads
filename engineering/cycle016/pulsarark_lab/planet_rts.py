"""Deterministic abstract fictional RTS rules, no client authority."""
from dataclasses import dataclass, replace
@dataclass(frozen=True)
class Unit:
    id: str
    side: str
    x: int
    y: int
    hp: int = 100
    kind: str = 'rover'
class Battle:
    def __init__(self, size=32):
        if type(size) is not int or not 8<=size<=128: raise ValueError('invalid map')
        self.size=size;self.units={};self.credits={'human':100,'android':100};self.tick=0
    def spawn(self,side,uid,x,y):
        if side not in self.credits or not isinstance(uid,str) or not uid or uid in self.units or len(self.units)>=128 or not self._inside(x,y) or self._occupied(x,y) or self.credits[side]<25: raise ValueError('cannot deploy')
        self.credits[side]-=25;self.units[uid]=Unit(uid,side,x,y)
    def _inside(self,x,y): return type(x) is int and type(y) is int and 0<=x<self.size and 0<=y<self.size
    def _occupied(self,x,y): return any(u.x==x and u.y==y for u in self.units.values())
    def _own(self,side,uid):
        u=self.units.get(uid)
        if not u or u.side!=side: raise ValueError('unit not controlled')
        return u
    def move(self,side,uid,x,y):
        u=self._own(side,uid)
        if not self._inside(x,y) or abs(u.x-x)+abs(u.y-y)!=1 or self._occupied(x,y): raise ValueError('invalid movement')
        self.units[uid]=replace(u,x=x,y=y)
    def attack(self,side,uid,target):
        u=self._own(side,uid);v=self.units.get(target)
        if not v or v.side==side or abs(u.x-v.x)+abs(u.y-v.y)>3: raise ValueError('invalid target')
        if v.hp<=20: del self.units[target]
        else: self.units[target]=replace(v,hp=v.hp-20)
    def step(self):
        self.tick+=1
        for side in self.credits: self.credits[side]=min(1000,self.credits[side]+2)
