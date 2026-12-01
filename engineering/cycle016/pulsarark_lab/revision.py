"""Additive monotonic revision tracking for isolated registry DBs.
Install before planning. No production migration is authorized or executed.
"""
from dataclasses import dataclass
from .merge_plan import MergePlanner, MergePlan

SCHEMA = '''
CREATE TABLE IF NOT EXISTS galaxy_revision (
 galaxy TEXT PRIMARY KEY REFERENCES galaxies(id), revision INTEGER NOT NULL CHECK(revision>=0));
INSERT OR IGNORE INTO galaxy_revision SELECT id,0 FROM galaxies;
CREATE TRIGGER IF NOT EXISTS rev_galaxy_add AFTER INSERT ON galaxies BEGIN
 INSERT INTO galaxy_revision VALUES(NEW.id,0); END;
CREATE TRIGGER IF NOT EXISTS rev_galaxy_change AFTER UPDATE ON galaxies BEGIN
 UPDATE galaxy_revision SET revision=revision+1 WHERE galaxy=NEW.id; END;
CREATE TRIGGER IF NOT EXISTS rev_seat_add AFTER INSERT ON seats BEGIN
 UPDATE galaxy_revision SET revision=revision+1 WHERE galaxy=NEW.galaxy; END;
CREATE TRIGGER IF NOT EXISTS rev_seat_change AFTER UPDATE ON seats BEGIN
 UPDATE galaxy_revision SET revision=revision+1 WHERE galaxy=OLD.galaxy OR galaxy=NEW.galaxy; END;
CREATE TRIGGER IF NOT EXISTS rev_seat_del AFTER DELETE ON seats BEGIN
 UPDATE galaxy_revision SET revision=revision+1 WHERE galaxy=OLD.galaxy; END;
'''


@dataclass(frozen=True)
class RevisionPlan:
    plan: MergePlan
    source_revision: int
    target_revision: int


class RevisionPlanner:
    def __init__(self, registry):
        self.registry=registry
        self.planner=MergePlanner(registry)
        with registry._connection() as db:
            db.executescript('BEGIN IMMEDIATE;'+SCHEMA+'COMMIT;')

    def _revision(self, db, galaxy):
        self.registry._galaxy(db,galaxy)
        return db.execute('SELECT revision FROM galaxy_revision WHERE galaxy=?',(galaxy,)).fetchone()[0]

    def plan(self, source, target):
        # Read revisions before and after the planner's consistent snapshot. Any
        # intervening mutation causes rejection rather than a falsely fresh plan.
        with self.registry._transaction(False) as db:
            a,b=self._revision(db,source),self._revision(db,target)
        plan=self.planner.plan(source,target)
        with self.registry._transaction(False) as db:
            end=(self._revision(db,source),self._revision(db,target))
        if (a,b)!=end:
            raise ValueError('registry changed while planning; retry')
        return RevisionPlan(plan,a,b)

    def revalidate(self, plan):
        current=self.plan(plan.plan.source,plan.plan.target)
        return current==plan and current.plan.passes_preflight
