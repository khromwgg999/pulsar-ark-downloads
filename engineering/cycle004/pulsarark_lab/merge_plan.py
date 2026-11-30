"""Read-only merge plans with snapshot fencing for the existing SQLite lab.
Validation is NOT migration authorization: no actual write/merge is performed.
"""
from dataclasses import dataclass
import hashlib
import json
from .galaxy import CAPACITY, GalaxyRegistry, Rejected

@dataclass(frozen=True)
class MergePlan:
    source: str
    target: str
    fingerprint: str
    source_count: int
    target_count: int
    remaining: int
    blockers: tuple[str, ...]

    @property
    def passes_preflight(self) -> bool:
        return not self.blockers

class MergePlanner:
    def __init__(self, registry: GalaxyRegistry):
        self.registry = registry

    def plan(self, source: str, target: str) -> MergePlan:
        self.registry._check_id(source)
        self.registry._check_id(target)
        if source == target:
            raise Rejected('distinct galaxies required')
        with self.registry._transaction(False) as db:
            return self._plan_snapshot(db, source, target)

    def _plan_snapshot(self, db, source, target):
        a = self.registry._galaxy(db, source)
        b = self.registry._galaxy(db, target)
        def seats(galaxy):
            return db.execute('SELECT player,state FROM seats WHERE galaxy=? ORDER BY player', (galaxy,)).fetchall()
        sa, sb = seats(source), seats(target)
        blockers = []
        if len(sa)+len(sb) > CAPACITY:
            blockers.append('capacity exceeded')
        if a[0] != b[0]:
            blockers.append('ruleset mismatch')
        if a[1] != 'open' or b[1] != 'open':
            blockers.append('galaxy not open')
        if {p for p,_ in sa} & {p for p,_ in sb}:
            blockers.append('duplicate player membership requires policy')
        snapshot = [1, [source, a, sa], [target, b, sb]]
        fingerprint = hashlib.sha256(json.dumps(snapshot, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()
        return MergePlan(source, target, fingerprint, len(sa), len(sb), CAPACITY-len(sa)-len(sb), tuple(blockers))

    def revalidate(self, plan: MergePlan) -> bool:
        """Check whether a read-only plan still matches current seats/rules/state.
        A future execution path must re-check INSIDE the fenced write transaction.
        Revalidation does not detect changes to state followed by restoration (ABA).
        """
        current = self.plan(plan.source, plan.target)
        return current == plan and current.passes_preflight
