"""Deterministic bounded AI civilization simulation; independent of human seats."""
from dataclasses import dataclass, replace
from hashlib import sha256
from .android_policy import can_expand, EXPANSION_COST

STYLES = ('scientist', 'merchant', 'expansionist', 'guardian')
@dataclass(frozen=True)
class Android:
    id: str
    style: str
    ore: int = 100
    tech: int = 0
    fleet: int = 1
    colonies: int = 1
    turn: int = 0
    last_expansion: int = 0
    def __post_init__(self):
        if not self.id or self.style not in STYLES or any(type(v) is not int or v < 0 for v in (self.ore,self.tech,self.fleet,self.colonies,self.turn,self.last_expansion)) or not 1 <= self.colonies <= 20 or not 1 <= self.fleet <= 100 or self.tech > 20 or self.ore > 10000 or self.last_expansion > self.turn:
            raise ValueError('invalid civilization')

# All styles develop the same three axes; preferences are relative rather
# than a fixed shopping order which can starve expensive research forever.
WEIGHTS = {'scientist': (18, 8, 10), 'merchant': (12, 8, 17),
           'expansionist': (10, 12, 19), 'guardian': (10, 19, 9)}

def advance(a: Android):
    """One trusted tick. Balanced utility + saving, never spend future income."""
    income = 8 * a.colonies
    upkeep = min(a.ore + income, a.fleet)
    ore = min(10000, a.ore + income - upkeep)
    weights = WEIGHTS[a.style]
    options = [('research', 'tech', 60+20*a.tech, a.tech<20, weights[0], a.tech+1),
               ('fleet', 'fleet', 45, a.fleet<100 and a.fleet+1<=income-2, weights[1], a.fleet+1),
               ('colony', 'colonies', EXPANSION_COST, can_expand(a.style,a.colonies,a.turn+1,a.last_expansion), weights[2], a.colonies)]
    # Severe legacy deficits can be recovered by mothballing one ship per tick.
    if a.fleet > income-2:
        return replace(a,ore=ore,fleet=max(1,a.fleet-1),turn=a.turn+1),'mothball'
    eligible = [o for o in options if o[3]]
    if not eligible:
        return replace(a,ore=ore,turn=a.turn+1),'save'
    # Integer ranking keeps decisions deterministic across platforms.
    name,field,cost,_,_,_ = max(eligible,key=lambda o:(o[4]*10000//o[5],-o[2],o[0]))
    if ore<cost:
        return replace(a,ore=ore,turn=a.turn+1),'save'
    return replace(a,ore=ore-cost,turn=a.turn+1,last_expansion=a.turn+1 if name=='colony' else a.last_expansion,**{field:getattr(a,field)+1}),name

def populate(seed, count=12):
    if not isinstance(seed,str) or not seed or type(count) is not int or not 0<=count<=50: raise ValueError('invalid AI population')
    return tuple(Android('ai-'+sha256(f'{seed}:{i}'.encode()).hexdigest()[:20], STYLES[i%len(STYLES)]) for i in range(count))
