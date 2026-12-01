"""Server-side visibility and versioned full/delta snapshots (lab, no transport)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Entity:
    id: str
    galaxy: str
    position: tuple[int,int,int]
    version: int
    kind: str
    audience: frozenset[str] | None = None  # None = public within AOI


@dataclass(frozen=True)
class Snapshot:
    player: str
    galaxy: str
    tick: int
    visible: tuple[Entity,...]


def snapshot(entities, *, player, galaxy, position, radius, tick, limit=512):
    if type(radius) is not int or radius < 0 or type(tick) is not int or tick < 0 or type(limit) is not int or not 1 <= limit <= 4096:
        raise ValueError('invalid replication budget')
    if len(position) != 3 or any(type(x) is not int for x in position):
        raise ValueError('invalid origin')
    result, seen = [], set()
    for e in entities:
        if e.id in seen:
            raise ValueError('duplicate entity id')
        seen.add(e.id)
        if len(e.position) != 3 or any(type(x) is not int for x in e.position) or type(e.version) is not int or e.version < 0:
            raise ValueError('invalid entity state')
        if e.galaxy != galaxy or e.audience is not None and player not in e.audience:
            continue
        d2 = sum((a-b)**2 for a,b in zip(e.position, position))
        if d2 <= radius**2:
            # Never include the private audience ACL in a wire-visible snapshot.
            result.append((d2,e.id,Entity(e.id,e.galaxy,e.position,e.version,e.kind)))
    return Snapshot(player,galaxy,tick,tuple(x[2] for x in sorted(result)[:limit]))


def delta(old, new):
    if (new.player,new.galaxy)!=(old.player,old.galaxy):
        raise ValueError('snapshot scope mismatch')
    if new.tick <= old.tick:
        raise ValueError('non-increasing tick')
    before = {e.id:e for e in old.visible}
    after = {e.id:e for e in new.visible}
    # Visibility removals must be sent even when no object state changed.
    return {'base_tick':old.tick,'tick':new.tick,
            'upsert':tuple(after[k] for k in sorted(after) if before.get(k) != after[k]),
            'remove':tuple(sorted(before.keys()-after.keys()))}


class SpatialIndex:
    """Immutable per-tick uniform grid; query is still filtered by exact AOI and ACL."""
    def __init__(self, entities, cell_size=100):
        if type(cell_size) is not int or cell_size <= 0:
            raise ValueError('invalid cell size')
        self.cell_size=cell_size
        self.cells={}
        self.entities={}
        seen=set()
        for e in entities:
            if e.id in seen:
                raise ValueError('duplicate entity id')
            seen.add(e.id)
            if len(e.position)!=3 or any(type(x) is not int for x in e.position) or type(e.version) is not int or e.version<0:
                raise ValueError('invalid entity state')
            key=tuple(x//cell_size for x in e.position)
            self.cells.setdefault((e.galaxy,*key),[]).append(e)
            self.entities.setdefault(e.galaxy,[]).append(e)

    def query(self, *, player, galaxy, position, radius, tick, limit=512):
        if len(position)!=3 or any(type(x) is not int for x in position) or type(radius) is not int or radius<0:
            raise ValueError('invalid origin or radius')
        lo=[(x-radius)//self.cell_size for x in position]
        hi=[(x+radius)//self.cell_size for x in position]
        volume=(hi[0]-lo[0]+1)*(hi[1]-lo[1]+1)*(hi[2]-lo[2]+1)
        world=self.entities.get(galaxy,())
        if volume > min(4096, max(1,len(world))):
            candidates=world
        else:
            candidates=(e for i in range(lo[0],hi[0]+1) for j in range(lo[1],hi[1]+1) for k in range(lo[2],hi[2]+1)
                        for e in self.cells.get((galaxy,i,j,k),()))
        return snapshot(candidates,player=player,galaxy=galaxy,position=position,radius=radius,tick=tick,limit=limit)
