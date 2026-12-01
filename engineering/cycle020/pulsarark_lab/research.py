"""Server-owned research DAG and persistent progression. Isolated SQLite reference lab."""
from collections import defaultdict, deque
from dataclasses import dataclass
from time import time_ns
from .economy import Economy, MAX_AMOUNT

SCHEMA = '''
CREATE TABLE IF NOT EXISTS research_jobs (
 id TEXT PRIMARY KEY NOT NULL, owner TEXT NOT NULL, galaxy TEXT NOT NULL,
 tech TEXT NOT NULL, ready_ms INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('pending','completed')),
 UNIQUE(galaxy,owner,tech));
CREATE INDEX IF NOT EXISTS research_scope_state ON research_jobs(galaxy,owner,state);
'''

@dataclass(frozen=True)
class Technology:
    id: str
    duration_ms: int
    costs: tuple[tuple[str,int], ...]
    requires: tuple[str, ...] = ()
    def __post_init__(self):
        Economy._ids(self.id)
        if type(self.duration_ms) is not int or not 1<=self.duration_ms<=30*24*3600*1000:
            raise ValueError('invalid duration')
        if not isinstance(self.costs,tuple) or not 1<=len(self.costs)<=16:
            raise ValueError('invalid costs')
        seen=set()
        for entry in self.costs:
            if not isinstance(entry,tuple) or len(entry)!=2:
                raise ValueError('invalid cost entry')
            resource,amount=entry
            Economy._ids(resource)
            if resource in seen or type(amount) is not int or not 1<=amount<=MAX_AMOUNT:
                raise ValueError('invalid cost quantity')
            seen.add(resource)
        if not isinstance(self.requires,tuple) or len(self.requires)>64:
            raise ValueError('invalid prerequisites')
        Economy._ids(*self.requires)
        if self.id in self.requires or len(set(self.requires))!=len(self.requires):
            raise ValueError('duplicate or self dependency')

class Research:
    def __init__(self, economy: Economy, technologies, *, clock=lambda:time_ns()//1_000_000, max_active=1):
        self.economy=economy; self.clock=clock; self.max_active=max_active
        definitions=tuple(technologies)
        if len(definitions)>4096 or type(max_active) is not int or not 1<=max_active<=16:
            raise ValueError('invalid research configuration')
        if any(not isinstance(t,Technology) for t in definitions):
            raise ValueError('invalid technology')
        self.technologies={t.id:t for t in definitions}
        if len(self.technologies)!=len(definitions):
            raise ValueError('duplicate technology')
        degree={t.id:len(t.requires) for t in definitions}; dependents=defaultdict(list)
        for t in definitions:
            for pre in t.requires:
                if pre not in self.technologies: raise ValueError('unknown prerequisite')
                dependents[pre].append(t.id)
        queue=deque(sorted(k for k,n in degree.items() if not n)); order=[]
        while queue:
            key=queue.popleft(); order.append(key)
            for child in sorted(dependents[key]):
                degree[child]-=1
                if not degree[child]: queue.append(child)
        if len(order)!=len(definitions): raise ValueError('technology dependency cycle')
        self.order=tuple(order)
        economy.install_schema(SCHEMA)

    def _time(self):
        now=self.clock()
        if type(now) is not int or not 0<=now<=10**15: raise ValueError('invalid server clock')
        return now

    @staticmethod
    def _completed(db, owner, galaxy):
        return frozenset(row[0] for row in db.execute("SELECT tech FROM research_jobs WHERE owner=? AND galaxy=? AND state='completed'",(owner,galaxy)))

    def status(self, authenticated_owner, authenticated_galaxy):
        Economy._ids(authenticated_owner,authenticated_galaxy)
        with self.economy.transaction() as db:
            return tuple(db.execute('SELECT tech,ready_ms,state FROM research_jobs WHERE owner=? AND galaxy=? ORDER BY tech',(authenticated_owner,authenticated_galaxy)))

    def start(self, job_id, authenticated_owner, authenticated_galaxy, technology_id):
        """Authenticated owner and membership must be resolved outside this lab."""
        Economy._ids(job_id,authenticated_owner,authenticated_galaxy,technology_id)
        args=(authenticated_owner,authenticated_galaxy,technology_id)
        with self.economy.transaction() as db:
            old=db.execute('SELECT owner,galaxy,tech,ready_ms,state FROM research_jobs WHERE id=?',(job_id,)).fetchone()
            if old:
                if old[:3]!=args: raise ValueError('job id conflict')
                return old[3:]
            tech=self.technologies.get(technology_id)
            if not tech: raise ValueError('unknown technology')
            if db.execute('SELECT 1 FROM research_jobs WHERE owner=? AND galaxy=? AND tech=?',args).fetchone():
                raise ValueError('technology already started')
            if not set(tech.requires)<=self._completed(db,*args[:2]):
                raise ValueError('prerequisites not completed')
            if db.execute("SELECT count(*) FROM research_jobs WHERE owner=? AND galaxy=? AND state='pending'",args[:2]).fetchone()[0]>=self.max_active:
                raise ValueError('research queue full')
            for resource,amount in tech.costs:
                if self.economy._balance(db,authenticated_owner,resource)<amount:
                    raise ValueError('insufficient resources')
            ready=self._time()+tech.duration_ms
            for resource,amount in tech.costs:
                db.execute('UPDATE balances SET amount=amount-? WHERE owner=? AND resource=?',(amount,authenticated_owner,resource))
            db.execute("INSERT INTO research_jobs VALUES(?,?,?,?,?,'pending')",(job_id,*args,ready))
            return ready,'pending'

    def complete(self, job_id, authenticated_owner, authenticated_galaxy):
        Economy._ids(job_id,authenticated_owner,authenticated_galaxy)
        with self.economy.transaction() as db:
            row=db.execute('SELECT ready_ms,state FROM research_jobs WHERE id=? AND owner=? AND galaxy=?',(job_id,authenticated_owner,authenticated_galaxy)).fetchone()
            if row is None: raise ValueError('unknown research job in authenticated scope')
            if row[1]=='completed': return 'already_completed'
            if self._time()<row[0]: raise ValueError('research not ready')
            db.execute("UPDATE research_jobs SET state='completed' WHERE id=?",(job_id,))
            return 'completed'
