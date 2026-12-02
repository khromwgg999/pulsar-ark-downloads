"""Trusted, read-only merger eligibility and atomic world provisioning in the lab.
30–60 elapsed UTC days is the initial policy; no live migration/scheduler.
"""
from dataclasses import dataclass
from hashlib import sha256
from time import time_ns
from .economy import Economy
from .exploration import Exploration
from .galaxy import GalaxyRegistry, Rejected
from .revision import RevisionPlanner, RevisionPlan
from .universe import VERSION, MIN_GALAXY_SYSTEMS, validate_system_count

DAY_SECONDS = 86400
EARLIEST = 30 * DAY_SECONDS
TARGET = 60 * DAY_SECONDS
MAX_TIMESTAMP = 253402300799  # 9999-12-31 UTC
SCHEMA = '''
CREATE TABLE IF NOT EXISTS galaxy_lifecycle (
 galaxy TEXT PRIMARY KEY NOT NULL REFERENCES galaxies(id),
 launched_at INTEGER NOT NULL CHECK(typeof(launched_at)='integer' AND launched_at>=0));
CREATE TRIGGER IF NOT EXISTS galaxy_lifecycle_immutable BEFORE UPDATE ON galaxy_lifecycle
 WHEN NEW.galaxy<>OLD.galaxy OR NEW.launched_at<>OLD.launched_at
 BEGIN SELECT RAISE(ABORT,'launch timestamp immutable'); END;
'''

@dataclass(frozen=True)
class World:
    galaxy: str
    launched_at: int
    seed: str
    systems: int
    version: int

@dataclass(frozen=True)
class LifecyclePlan:
    revision_plan: RevisionPlan
    source: World | None
    target: World | None
    earliest_at: int | None
    target_at: int | None
    phase: str
    blockers: tuple[str, ...]
    expected_systems: int | None

    @property
    def passes_preflight(self):
        return not self.blockers

class GalaxyLifecycle:
    def __init__(self, path, *, clock=lambda:time_ns()//1_000_000_000):
        self.registry=GalaxyRegistry(path)
        self.exploration=Exploration(Economy(path))
        self.revisions=RevisionPlanner(self.registry)
        self.clock=clock
        with self.registry._connection() as db:
            db.executescript('BEGIN IMMEDIATE;'+SCHEMA+'COMMIT;')

    def _now(self):
        value=self.clock()
        if type(value) is not int or not 0<=value<=MAX_TIMESTAMP-TARGET:
            raise Rejected('invalid server clock')
        return value

    @staticmethod
    def _world(db, galaxy):
        row=db.execute('''SELECT l.launched_at,w.seed,w.count,w.generator_version
          FROM galaxy_lifecycle l JOIN discovery_worlds w ON w.galaxy=l.galaxy
          WHERE l.galaxy=?''',(galaxy,)).fetchone()
        return World(galaxy,*row) if row else None

    def launch(self, galaxy, ruleset, systems=MIN_GALAXY_SYSTEMS):
        """New world only, using server launch time and a distinct deterministic seed.
        Existing unregistered worlds must be assessed, not silently recreated.
        """
        self.registry._check_id(galaxy); self.registry._check_id(ruleset)
        validate_system_count(systems)
        seed='pulsarark-world-v1-'+sha256(galaxy.encode('utf-8')).hexdigest()
        with self.registry._transaction(True) as db:
            now=self._now()
            row=db.execute('SELECT ruleset,state FROM galaxies WHERE id=?',(galaxy,)).fetchone()
            if row:
                current=self._world(db,galaxy)
                if current is None or row[0]!=ruleset or (current.seed,current.systems,current.version)!=(seed,systems,VERSION):
                    raise Rejected('existing galaxy configuration conflict')
                return current
            if db.execute('SELECT 1 FROM discovery_worlds WHERE galaxy=? OR seed=?',(galaxy,seed)).fetchone():
                raise Rejected('existing discovery catalog conflict')
            db.execute("INSERT INTO galaxies VALUES(?,?,'open')",(galaxy,ruleset))
            db.execute('INSERT INTO discovery_worlds VALUES(?,?,?,?)',(galaxy,seed,systems,VERSION))
            db.execute('INSERT INTO galaxy_lifecycle VALUES(?,?)',(galaxy,now))
            return World(galaxy,now,seed,systems,VERSION)

    def register_existing_launch(self, galaxy, launched_at):
        """Trusted administrative registration of a *verified* historical launch.
        Never estimates age or regenerates a legacy catalog. No production import.
        """
        self.registry._check_id(galaxy)
        with self.registry._transaction(True) as db:
            now=self._now()
            if type(launched_at) is not int or not 0<=launched_at<=now:
                raise Rejected('verified past launch timestamp required')
            self.registry._galaxy(db,galaxy)
            if not db.execute('SELECT 1 FROM discovery_worlds WHERE galaxy=?',(galaxy,)).fetchone():
                raise Rejected('existing world catalog required')
            row=db.execute('SELECT launched_at FROM galaxy_lifecycle WHERE galaxy=?',(galaxy,)).fetchone()
            if row and row[0]!=launched_at:
                raise Rejected('launch timestamp conflict')
            if not row:
                db.execute('INSERT INTO galaxy_lifecycle VALUES(?,?)',(galaxy,launched_at))
            return self._world(db,galaxy)

    def plan(self, source, target):
        self.registry._check_id(source); self.registry._check_id(target)
        if source==target: raise Rejected('distinct galaxies required')
        with self.registry._transaction(False) as db:
            return self._plan_snapshot(db,source,target,self._now())

    def _plan_snapshot(self, db, source, target, now):
        base=self.revisions.planner._plan_snapshot(db,source,target)
        revisions=RevisionPlan(base,self.revisions._revision(db,source),self.revisions._revision(db,target))
        a,b=self._world(db,source),self._world(db,target)
        blockers=list(base.blockers)
        earliest=target_at=expected=None
        phase='unknown'
        if a is None or b is None:
            blockers.append('verified launch and world catalog required for both galaxies')
        else:
            counts_valid=True
            for w in (a,b):
                try: validate_system_count(w.systems)
                except ValueError:
                    counts_valid=False
                    blockers.append(f'{w.galaxy}: invalid system count')
                if w.version!=VERSION: blockers.append(f'{w.galaxy}: unsupported generation version')
                if w.launched_at>now: blockers.append(f'{w.galaxy}: launch in future')
            # Both galaxies must have reached the minimum age. Prioritize a
            # compatible pair by the younger world's 60-day target.
            earliest=max(a.launched_at,b.launched_at)+EARLIEST
            target_at=max(a.launched_at,b.launched_at)+TARGET
            if now<earliest:
                phase='too_early'; blockers.append('both galaxies must reach 30 elapsed days')
            elif now<target_at:
                phase='window'
            else:
                phase='overdue'  # not permission to override blockers
            if a.seed==b.seed:
                blockers.append('system ID namespace collision: shared generation seed')
            elif counts_valid and a.version==b.version==VERSION:
                expected=a.systems+b.systems
        return LifecyclePlan(revisions,a,b,earliest,target_at,phase,tuple(blockers),expected)

    def candidate_pairs(self, limit=20):
        """Rank compatible candidates in one consistent read snapshot.
        Proposals may overlap; never execute them as an unvalidated batch.
        """
        if type(limit) is not int or not 1<=limit<=100:
            raise Rejected('invalid candidate limit')
        with self.registry._transaction(False) as db:
            now=self._now()
            rows=db.execute("""SELECT g.id FROM galaxies g JOIN galaxy_lifecycle l ON l.galaxy=g.id
                WHERE g.state='open' AND l.launched_at<=? ORDER BY g.id""",(now-EARLIEST,)).fetchall()
            result=[]
            for i,(a,) in enumerate(rows):
                for (b,) in rows[i+1:]:
                    p=self._plan_snapshot(db,a,b,now)
                    if p.passes_preflight:
                        result.append(p)
            result.sort(key=lambda p:(p.target_at,p.revision_plan.plan.remaining,p.source.galaxy,p.target.galaxy))
            return tuple(result[:limit])

    def rehearse(self, plan):
        """Policy-aware seat rehearsal. Recheck age, catalog and revisions in the
        same scratch transaction as the seat move. No world objects are moved.
        """
        from .merge_rehearsal import _rehearse_merge
        if not isinstance(plan,LifecyclePlan) or not plan.passes_preflight:
            raise Rejected('valid lifecycle preflight required')
        def check(db):
            p=plan.revision_plan.plan
            current=self._plan_snapshot(db,p.source,p.target,self._now())
            # Moving from window to overdue is valid; metadata changes are not.
            if (not current.passes_preflight or current.source!=plan.source or
                    current.target!=plan.target or current.revision_plan!=plan.revision_plan):
                raise Rejected('stale or blocked lifecycle plan')
        return _rehearse_merge(self.registry.path,plan.revision_plan,check=check)
