"""SQLite lab: capacity registry and read-only merge preflight.
All methods are trusted administrative lab operations, not network endpoints.
No automatic expiry, removal of players or actual merge is implemented.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import sqlite3
from pathlib import Path

CAPACITY = 100
SCHEMA = '''
CREATE TABLE IF NOT EXISTS galaxies (
 id TEXT PRIMARY KEY NOT NULL CHECK(length(id)>0),
 ruleset TEXT NOT NULL CHECK(length(ruleset)>0),
 state TEXT NOT NULL CHECK(state IN ('open','frozen','retired'))
);
CREATE TABLE IF NOT EXISTS seats (
 galaxy TEXT NOT NULL REFERENCES galaxies(id),
 player TEXT NOT NULL CHECK(length(player)>0),
 state TEXT NOT NULL CHECK(state IN ('reserved','occupied')),
 PRIMARY KEY(galaxy,player)
);
CREATE TRIGGER IF NOT EXISTS seats_insert_capacity BEFORE INSERT ON seats
 WHEN NOT EXISTS (SELECT 1 FROM seats WHERE galaxy=NEW.galaxy AND player=NEW.player)
 AND (SELECT count(*) FROM seats WHERE galaxy=NEW.galaxy)>=100
 BEGIN SELECT RAISE(ABORT,'capacity exceeded'); END;
CREATE TRIGGER IF NOT EXISTS seats_update_capacity BEFORE UPDATE OF galaxy ON seats
 WHEN NEW.galaxy<>OLD.galaxy AND (SELECT count(*) FROM seats WHERE galaxy=NEW.galaxy)>=100
 BEGIN SELECT RAISE(ABORT,'capacity exceeded'); END;
CREATE TRIGGER IF NOT EXISTS seats_insert_open BEFORE INSERT ON seats
 WHEN (SELECT state FROM galaxies WHERE id=NEW.galaxy)<>'open'
 BEGIN SELECT RAISE(ABORT,'galaxy not open'); END;
CREATE TRIGGER IF NOT EXISTS seats_update_open BEFORE UPDATE ON seats
 WHEN (SELECT state FROM galaxies WHERE id=NEW.galaxy)<>'open'
 OR (SELECT state FROM galaxies WHERE id=OLD.galaxy)<>'open'
 BEGIN SELECT RAISE(ABORT,'galaxy not open'); END;
'''

class Rejected(ValueError):
    """Domain-level rejection, not a transient database failure."""

@dataclass(frozen=True)
class MergeReport:
    source: str
    target: str
    source_reserved: int
    source_occupied: int
    target_reserved: int
    target_occupied: int
    combined: int
    remaining: int
    blockers: tuple[str, ...]
    pending: tuple[str, ...] = (
        'world/economy/territory compatibility', 'alliance and object identity mapping',
        'progress and inventory integrity', 'backup and restore rehearsal',
        'authority fencing and approved migration policy',
    )

    @property
    def passes_capacity_preflight(self) -> bool:
        return not self.blockers

class GalaxyRegistry:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path == ':memory:':
            raise ValueError('Use a temporary database file; connections are per operation')
        with self._connection() as db:
            db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + "\nCOMMIT;")

    @contextmanager
    def _connection(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.execute('PRAGMA foreign_keys=ON')
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _transaction(self, write: bool):
        with self._connection() as db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    @staticmethod
    def _check_id(value: str):
        if not isinstance(value, str) or not value.strip() or len(value)>128:
            raise Rejected('invalid identifier')

    @staticmethod
    def _galaxy(db, galaxy):
        row=db.execute('SELECT ruleset,state FROM galaxies WHERE id=?',(galaxy,)).fetchone()
        if row is None:
            raise Rejected('unknown galaxy')
        return row

    def add_galaxy(self, galaxy: str, ruleset: str, state: str='open'):
        self._check_id(galaxy); self._check_id(ruleset)
        if state not in ('open','frozen','retired'):
            raise Rejected('invalid galaxy state')
        with self._transaction(True) as db:
            db.execute('INSERT INTO galaxies VALUES (?,?,?)',(galaxy,ruleset,state))

    def reserve(self, galaxy: str, player: str) -> str:
        """Retries return current state; never downgrade an occupied seat."""
        self._check_id(galaxy); self._check_id(player)
        with self._transaction(True) as db:
            if self._galaxy(db,galaxy)[1] != 'open':
                raise Rejected('galaxy not open')
            row=db.execute('SELECT state FROM seats WHERE galaxy=? AND player=?',(galaxy,player)).fetchone()
            if row:
                return row[0]
            if db.execute('SELECT count(*) FROM seats WHERE galaxy=?',(galaxy,)).fetchone()[0]>=CAPACITY:
                raise Rejected('capacity exceeded')
            db.execute('INSERT INTO seats VALUES (?,?,?)',(galaxy,player,'reserved'))
            return 'reserved'

    def occupy(self, galaxy: str, player: str) -> str:
        self._check_id(galaxy); self._check_id(player)
        with self._transaction(True) as db:
            if self._galaxy(db,galaxy)[1] != 'open':
                raise Rejected('galaxy not open')
            row=db.execute('SELECT state FROM seats WHERE galaxy=? AND player=?',(galaxy,player)).fetchone()
            if row is None:
                raise Rejected('reservation required')
            if row[0]=='reserved':
                db.execute("UPDATE seats SET state='occupied' WHERE galaxy=? AND player=?",(galaxy,player))
            return 'occupied'

    def cancel_reservation(self, galaxy: str, player: str) -> bool:
        """Only a trusted caller may cancel a reservation; occupied progress untouched."""
        self._check_id(galaxy); self._check_id(player)
        with self._transaction(True) as db:
            if self._galaxy(db,galaxy)[1] != 'open':
                raise Rejected('galaxy not open')
            cur=db.execute("DELETE FROM seats WHERE galaxy=? AND player=? AND state='reserved'",(galaxy,player))
            return cur.rowcount==1

    @staticmethod
    def _counts(db, galaxy):
        rows=dict(db.execute('SELECT state,count(*) FROM seats WHERE galaxy=? GROUP BY state',(galaxy,)))
        return rows.get('reserved',0),rows.get('occupied',0)

    def counts(self, galaxy: str) -> tuple[int,int]:
        with self._transaction(False) as db:
            self._galaxy(db,galaxy)
            return self._counts(db,galaxy)

    def preflight(self, source: str, target: str) -> MergeReport:
        """Consistent read snapshot only. Never grants authority to execute a migration."""
        self._check_id(source); self._check_id(target)
        if source==target:
            raise Rejected('distinct galaxies required')
        with self._transaction(False) as db:
            a=self._galaxy(db,source); b=self._galaxy(db,target)
            sr,so=self._counts(db,source); tr,to=self._counts(db,target)
            combined=sr+so+tr+to
            blockers=[]
            if combined>CAPACITY: blockers.append('capacity exceeded')
            if a[0]!=b[0]: blockers.append('ruleset mismatch')
            if a[1]!='open' or b[1]!='open': blockers.append('galaxy not open')
            if db.execute('SELECT 1 FROM seats a JOIN seats b ON a.player=b.player WHERE a.galaxy=? AND b.galaxy=? LIMIT 1',(source,target)).fetchone():
                blockers.append('duplicate player membership requires policy')
            return MergeReport(source,target,sr,so,tr,to,combined,CAPACITY-combined,tuple(blockers))
