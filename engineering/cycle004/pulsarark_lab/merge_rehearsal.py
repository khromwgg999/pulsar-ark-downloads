"""Seat-only merge rehearsal in an in-memory backup. Never writes the source database."""
from dataclasses import dataclass
import hashlib
import json
import sqlite3
from pathlib import Path
from .galaxy import CAPACITY, Rejected
from .revision import RevisionPlan

@dataclass(frozen=True)
class Rehearsal:
    source: str
    target: str
    transferred: int
    combined: int
    remaining: int
    reserved: int
    occupied: int
    source_state: str
    scope: str = 'seat-registry-only; no production migration'


def _seats(db, galaxy):
    return db.execute('SELECT player,state FROM seats WHERE galaxy=? ORDER BY player',(galaxy,)).fetchall()


def _state(db, galaxy):
    row = db.execute('SELECT g.ruleset,g.state,r.revision FROM galaxies g JOIN galaxy_revision r ON r.galaxy=g.id WHERE g.id=?',(galaxy,)).fetchone()
    if row is None:
        raise Rejected('unknown galaxy or missing revision')
    return row


def rehearse_merge(path, plan: RevisionPlan):
    """Check revisions and full membership in one fenced scratch transaction.
    No live migration, economy merge, territory mapping or authority switch.
    """
    return _rehearse_merge(path, plan)


def _rehearse_merge(path, plan: RevisionPlan, *, check=None):
    """Internal scratch implementation; lifecycle caller supplies policy recheck."""
    if not isinstance(plan, RevisionPlan):
        raise Rejected('revision plan required')
    p=plan.plan
    if p.source==p.target or not p.passes_preflight:
        raise Rejected('invalid or blocked plan')
    source = sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True, timeout=15)
    scratch = sqlite3.connect(':memory:', isolation_level=None)
    try:
        source.backup(scratch)
        scratch.execute('PRAGMA foreign_keys=ON')
        scratch.execute('BEGIN IMMEDIATE')
        if check is not None:
            check(scratch)
        a,b = _state(scratch,p.source),_state(scratch,p.target)
        sa,sb = _seats(scratch,p.source),_seats(scratch,p.target)
        fingerprint=hashlib.sha256(json.dumps([1,[p.source,a[:2],sa],[p.target,b[:2],sb]],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        if (a[2],b[2],fingerprint)!=(plan.source_revision,plan.target_revision,p.fingerprint):
            raise Rejected('stale plan')
        if a[0]!=b[0] or a[1]!='open' or b[1]!='open' or len(sa)+len(sb)>CAPACITY:
            raise Rejected('incompatible worlds')
        if {x[0] for x in sa}&{x[0] for x in sb}:
            raise Rejected('duplicate player membership')
        # Only the backup is mutated; existing seat triggers enforce the capacity.
        scratch.execute('UPDATE seats SET galaxy=? WHERE galaxy=?',(p.target,p.source))
        scratch.execute("UPDATE galaxies SET state='retired' WHERE id=?",(p.source,))
        expected=sorted(sa+sb)
        if _seats(scratch,p.source) or _seats(scratch,p.target)!=expected or scratch.execute('PRAGMA foreign_key_check').fetchall():
            raise Rejected('post-merge integrity failure')
        result=Rehearsal(p.source,p.target,len(sa),len(expected),CAPACITY-len(expected),sum(s=='reserved' for _,s in expected),sum(s=='occupied' for _,s in expected),_state(scratch,p.source)[1])
        scratch.rollback()
        return result
    finally:
        scratch.close()
        source.close()
