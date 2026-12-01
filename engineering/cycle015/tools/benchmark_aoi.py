"""Synthetic AOI benchmark, not a 100-client network/load test."""
from time import perf_counter
from random import Random
import json
from pulsarark_lab.replication import Entity, SpatialIndex, snapshot

def run():
    rng=Random(42)
    entities=[Entity(str(i),'g',tuple(rng.randrange(-2500,2501) for _ in range(3)),1,'ship',None if i%4 else frozenset({'p0'})) for i in range(10000)]
    viewers=[dict(player=f'p{i}',galaxy='g',position=tuple(rng.randrange(-2500,2501) for _ in range(3)),radius=400,tick=1,limit=512) for i in range(100)]
    t=perf_counter(); a=[snapshot(entities,**v) for v in viewers]; brute=perf_counter()-t
    t=perf_counter(); idx=SpatialIndex(entities,200); build=perf_counter()-t
    t=perf_counter(); b=[idx.query(**v) for v in viewers]; indexed=perf_counter()-t
    assert a==b
    return {'entities':len(entities),'viewers':len(viewers),'visible_total':sum(len(s.visible) for s in a),'reference_seconds':brute,'grid_build_seconds':build,'grid_query_seconds':indexed,'outputs_equal':True,'environment':'local Python synthetic computation; no network, Godot or DB'}

if __name__=='__main__': print(json.dumps(run(),indent=2))
