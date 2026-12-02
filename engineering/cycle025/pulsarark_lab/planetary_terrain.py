"""Versioned battlefield layouts for new surface operations.
Pure seed-based generation; saved battles keep their exact blocked cells.
Terrain is a fictional local map, not a reconstruction of a real planet.
"""
from hashlib import sha256
from collections import deque
from .planetary_operations import Operation
from . import rts_rules

VERSION=1
BIOMES={'rocky':('basalt_plateau','dust_highlands'), 'ice':('ice_ridges','frozen_basin')}
BLOCK_PAIRS={'basalt_plateau':16,'dust_highlands':12,'ice_ridges':18,'frozen_basin':10}


def reachable(size,blocked,start):
    seen={start};queue=deque([start])
    while queue:
        x,y=queue.popleft()
        for p in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
            if 0<=p[0]<size and 0<=p[1]<size and p not in blocked and p not in seen:
                seen.add(p);queue.append(p)
    return seen


def operation_for(body,kind,*,ruleset=1,profile=None,size=None,factions=None):
    if type(ruleset) is int and ruleset == rts_rules.WORLD_VERSION:
        from . import planetary_battlefield
        selected_size=planetary_battlefield.DEFAULT_SIZE if size is None else size
        blocked,surface,deposits=planetary_battlefield.generate(body,kind,selected_size,profile)
        op=Operation(selected_size,blocked,ruleset=ruleset,factions=factions)
        op.surface=surface;op.biome=surface['profile_id'];op.deposits=deposits
        return op
    if profile is not None or size is not None or factions is not None:
        raise ValueError('custom surface maps require ruleset 10')
    if not isinstance(body,str) or not 0<len(body)<=128 or kind not in BIOMES:
        raise ValueError('unsupported surface operation')
    seed=sha256(f'planetary-terrain-v{VERSION}:{body}:{kind}'.encode()).digest()
    biome=BIOMES[kind][seed[0]%2];size=24
    # Mirror obstacles, not base/objective coordinates (existing rules preserved).
    # The diagonal and central corridors remain open; keep construction zones clear.
    candidates=[]
    for x in range(5,19):
        for y in range(5,19):
            mirror=(size-1-x,size-1-y)
            if (x,y)>=mirror or abs(x-y)<=2 or x in (11,12) or y in (11,12):continue
            candidates.append(((x,y),mirror))
    candidates.sort(key=lambda pair:sha256(seed+bytes(pair[0])).digest())
    blocked=set()
    for pair in candidates:
        tentative=blocked|set(pair)
        if len(reachable(size,tentative,(1,1)))==size*size-len(tentative):blocked=tentative
        if len(blocked)>=BLOCK_PAIRS[biome]*2:break
    op=Operation(size,blocked,ruleset=ruleset);op.biome=biome
    return op
