"""Fictional ship fitting reference: fixed slots, mass, power, heat, priorities.
Internal deterministic simulation. No production balance or network authority.
"""
from dataclasses import dataclass
from typing import Mapping

@dataclass(frozen=True)
class Module:
    id: str
    slot: str
    mass: int
    draw: int
    heat: int
    supply: int = 0
    cooling: int = 0
    priority: int = 50

@dataclass(frozen=True)
class Hull:
    id: str
    slots: tuple[str, ...]
    mass_limit: int
    base_mass: int
    heat_limit: int

@dataclass(frozen=True)
class Fit:
    hull: Hull
    modules: tuple[Module | None, ...]

@dataclass(frozen=True)
class Telemetry:
    powered: tuple[int, ...]
    offline: tuple[int, ...]
    generation: int
    consumption: int
    temperature: int
    overheated: bool

# Server-controlled prototype catalogue. All numbers are abstract game units.
MODULES = {m.id:m for m in (
    Module('core-I','core',12,0,3,supply=45,priority=0),
    Module('core-II','core',22,0,7,supply=80,priority=0),
    Module('drive-I','drive',15,18,8,priority=10),
    Module('drive-II','drive',24,28,16,priority=10),
    Module('radiator-I','cooling',8,3,1,cooling=18,priority=5),
    Module('radiator-II','cooling',17,6,2,cooling=40,priority=5),
    Module('scanner','utility',6,10,6,priority=20),
    Module('pulse','utility',9,12,8,priority=25),
    Module('disruptor','utility',14,20,15,priority=25),
    Module('shield','utility',10,20,11,priority=30),
    Module('salvage','utility',12,12,8,priority=40),
    Module('cargo','utility',7,0,0,priority=50),
)}
HULLS = {'ark-scout':Hull('ark-scout',('core','drive','cooling','utility','utility'),100,20,80),
         'ark-industrial':Hull('ark-industrial',('core','drive','cooling','utility','utility','utility'),150,35,110)}

def fit_ship(hull_id: str, slots: tuple[str | None, ...]) -> Fit:
    hull = HULLS.get(hull_id)
    if not hull or not isinstance(slots, tuple) or len(slots)!=len(hull.slots):
        raise ValueError('invalid hull/slot count')
    fitted=[]
    for i, module_id in enumerate(slots):
        if module_id is None:
            if hull.slots[i] in ('core','drive'): raise ValueError('required module')
            fitted.append(None); continue
        m=MODULES.get(module_id)
        if m is None or m.slot!=hull.slots[i]: raise ValueError('incompatible module')
        fitted.append(m)
    if hull.base_mass+sum(m.mass for m in fitted if m)>hull.mass_limit:
        raise ValueError('mass limit exceeded')
    return Fit(hull,tuple(fitted))

def simulate(fit: Fit, temperature: int, disabled: frozenset[int]=frozenset()) -> Telemetry:
    """One server simulation tick. Critical systems allocated first. Heat is bounded."""
    if type(temperature) is not int or not 0<=temperature<=fit.hull.heat_limit*2:
        raise ValueError('invalid thermal state')
    if not isinstance(disabled,frozenset) or any(type(i) is not int or not 0<=i<len(fit.modules) for i in disabled):
        raise ValueError('invalid disabled modules')
    active=[(i,m) for i,m in enumerate(fit.modules) if m is not None and i not in disabled]
    generation=sum(m.supply for _,m in active)
    available=generation; powered=[]; heat=0; cooling=0
    # A passive cargo module consumes no power. Active equipment is shed under heat.
    for i,m in sorted(active,key=lambda pair:(pair[1].priority,pair[0])):
        if m.draw>available or (temperature>=fit.hull.heat_limit and m.priority>=30 and m.draw>0):
            continue
        available-=m.draw;powered.append(i);heat+=m.heat;cooling+=m.cooling
    t=max(0,min(fit.hull.heat_limit*2,temperature+heat-cooling))
    offline=tuple(i for i,m in enumerate(fit.modules) if m is not None and i not in powered)
    return Telemetry(tuple(sorted(powered)),offline,generation,generation-available,t,t>=fit.hull.heat_limit)
