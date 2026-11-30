"""Server-owned production recipes and transactional jobs (isolated SQLite lab).
Call only after server-side identity/ownership validation. No client recipe or time fields.
"""
from dataclasses import dataclass
import json
from time import time_ns
from .economy import Economy, MAX_AMOUNT

SCHEMA = '''
CREATE TABLE IF NOT EXISTS production_jobs (
 id TEXT PRIMARY KEY NOT NULL, owner TEXT NOT NULL, recipe TEXT NOT NULL,
 rules TEXT NOT NULL, ready_ms INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('pending','claimed')));
CREATE INDEX IF NOT EXISTS jobs_owner_state ON production_jobs(owner,state);
'''

@dataclass(frozen=True)
class Recipe:
    id: str
    duration_ms: int
    inputs: tuple[tuple[str,int],...]
    outputs: tuple[tuple[str,int],...]

    def __post_init__(self):
        Economy._ids(self.id)
        if type(self.duration_ms) is not int or not 1 <= self.duration_ms <= 30*24*3600*1000:
            raise ValueError('invalid duration')
        for group in (self.inputs,self.outputs):
            if not isinstance(group,tuple) or not group or len(group)>16:
                raise ValueError('invalid recipe resources')
            seen=set()
            for k,v in group:
                Economy._ids(k)
                if k in seen or type(v) is not int or not 0 < v <= MAX_AMOUNT:
                    raise ValueError('invalid recipe resource quantity')
                seen.add(k)

    def payload(self):
        return json.dumps([self.duration_ms,sorted(self.inputs),sorted(self.outputs)],separators=(',',':'))

class Production:
    def __init__(self, economy: Economy, recipes, *, clock=lambda:time_ns()//1_000_000, max_active=8):
        self.economy=economy
        recipes=tuple(recipes)
        self.recipes={r.id:r for r in recipes}
        if len(self.recipes)!=len(recipes) or type(max_active) is not int or not 1<=max_active<=100:
            raise ValueError('invalid production config')
        self.clock=clock
        self.max_active=max_active
        with economy.transaction() as db:
            db.executescript(SCHEMA)

    def _time(self):
        now=self.clock()
        if type(now) is not int or not 0 <= now <= 10**15:
            raise ValueError('invalid server clock')
        return now

    def start(self, job_id, authenticated_owner, recipe_id):
        self.economy._ids(job_id,authenticated_owner,recipe_id)
        with self.economy.transaction() as db:
            previous=db.execute('SELECT owner,recipe,ready_ms,state FROM production_jobs WHERE id=?',(job_id,)).fetchone()
            if previous:
                if previous[:2]!=(authenticated_owner,recipe_id):
                    raise ValueError('job id conflict')
                return (previous[2],previous[3])
            recipe=self.recipes.get(recipe_id)
            if recipe is None:
                raise ValueError('unknown recipe')
            if db.execute("SELECT count(*) FROM production_jobs WHERE owner=? AND state='pending'",(authenticated_owner,)).fetchone()[0]>=self.max_active:
                raise ValueError('queue full')
            for resource,amount in recipe.inputs:
                if self.economy._balance(db,authenticated_owner,resource)<amount:
                    raise ValueError('insufficient input')
            ready=self._time()+recipe.duration_ms
            for resource,amount in recipe.inputs:
                db.execute('UPDATE balances SET amount=amount-? WHERE owner=? AND resource=?',(amount,authenticated_owner,resource))
            db.execute("INSERT INTO production_jobs VALUES(?,?,?,?,?,'pending')",(job_id,authenticated_owner,recipe_id,recipe.payload(),ready))
            return (ready,'pending')

    def claim(self, job_id, authenticated_owner):
        self.economy._ids(job_id,authenticated_owner)
        with self.economy.transaction() as db:
            job=db.execute('SELECT rules,ready_ms,state FROM production_jobs WHERE id=? AND owner=?',(job_id,authenticated_owner)).fetchone()
            if not job:
                raise ValueError('unknown job')
            if job[2]=='claimed':
                return 'already_claimed'
            if self._time()<job[1]:
                raise ValueError('not ready')
            _,_,outputs=json.loads(job[0])
            for resource,amount in outputs:
                if self.economy._balance(db,authenticated_owner,resource)+amount>MAX_AMOUNT:
                    raise ValueError('output overflow')
            for resource,amount in outputs:
                db.execute('INSERT INTO balances VALUES(?,?,?) ON CONFLICT(owner,resource) DO UPDATE SET amount=amount+excluded.amount',(authenticated_owner,resource,amount))
            db.execute("UPDATE production_jobs SET state='claimed' WHERE id=?",(job_id,))
            return 'claimed'
