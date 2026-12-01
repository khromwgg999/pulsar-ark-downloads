"""Transactional fleet travel reference lab. Server identity, membership and map are trusted inputs."""
from dataclasses import dataclass
import json
from time import time_ns
from .economy import Economy
from .navigation import Lane, shortest_route
from . import fleet_condition as wear
from . import fleet_roster_state as roster

SCHEMA = '''
CREATE TABLE IF NOT EXISTS fleets (
 id TEXT PRIMARY KEY NOT NULL, owner TEXT NOT NULL, galaxy TEXT NOT NULL, system TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS journeys (
 id TEXT PRIMARY KEY NOT NULL, fleet TEXT NOT NULL, owner TEXT NOT NULL,
 galaxy TEXT NOT NULL, destination TEXT NOT NULL, route TEXT NOT NULL,
 fuel INTEGER NOT NULL CHECK(fuel>0), ready_ms INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('travelling','arrived')));
CREATE UNIQUE INDEX IF NOT EXISTS one_journey_per_fleet ON journeys(fleet) WHERE state='travelling';
'''

@dataclass(frozen=True)
class Journey:
    id: str
    fleet: str
    destination: str
    route: tuple[str, ...]
    fuel: int
    ready_ms: int
    state: str

class FleetTravel:
    def __init__(self, economy: Economy, maps, *, clock=lambda: time_ns()//1_000_000):
        self.economy = economy
        self.clock = clock
        self.maps = {key: tuple(lanes) for key, lanes in maps.items()}
        self.systems = {}
        for galaxy, lanes in self.maps.items():
            Economy._ids(galaxy)
            if not lanes or len(lanes) > 100_000:
                raise ValueError('invalid map size')
            nodes = set()
            for lane in lanes:
                if not isinstance(lane, Lane) or type(lane.cost) is not int or not 1 <= lane.cost <= 10**12 or type(lane.enabled) is not bool:
                    raise ValueError('invalid lane')
                Economy._ids(lane.start, lane.end)
                if lane.start == lane.end:
                    raise ValueError('invalid self lane')
                nodes.update((lane.start, lane.end))
            self.systems[galaxy] = frozenset(nodes)
        economy.install_schema(SCHEMA+wear.SCHEMA+roster.SCHEMA)

    def _time(self):
        now = self.clock()
        if type(now) is not int or not 0 <= now <= 10**15:
            raise ValueError('invalid server clock')
        return now

    @staticmethod
    def _journey(row):
        return Journey(row[0], row[1], row[4], tuple(json.loads(row[5])), row[6], row[7], row[8])

    def _fleet(self, db, fleet_id, owner, galaxy):
        row = db.execute('SELECT system FROM fleets WHERE id=? AND owner=? AND galaxy=?', (fleet_id,owner,galaxy)).fetchone()
        if row is None:
            raise ValueError('unknown fleet in authenticated scope')
        return row[0]

    def register_fleet(self, fleet_id, owner, galaxy, system):
        """Trusted bootstrap only. Never expose as a client command."""
        Economy._ids(fleet_id, owner, galaxy, system)
        if system not in self.systems.get(galaxy, ()):
            raise ValueError('unknown system')
        with self.economy.transaction() as db:
            db.execute('INSERT INTO fleets VALUES(?,?,?,?)', (fleet_id,owner,galaxy,system))

    def location(self, fleet_id, authenticated_owner, authenticated_galaxy):
        Economy._ids(fleet_id,authenticated_owner,authenticated_galaxy)
        with self.economy.transaction() as db:
            return self._fleet(db,fleet_id,authenticated_owner,authenticated_galaxy)

    def launch(self, request_id, fleet_id, authenticated_owner, authenticated_galaxy, destination, *, allowed):
        """Allowed systems must be derived by server authorization, never from client payload."""
        Economy._ids(request_id,fleet_id,authenticated_owner,authenticated_galaxy,destination)
        with self.economy.transaction() as db:
            origin = self._fleet(db,fleet_id,authenticated_owner,authenticated_galaxy)
            old = db.execute('SELECT * FROM journeys WHERE id=?',(request_id,)).fetchone()
            if old:
                if old[1:5] != (fleet_id,authenticated_owner,authenticated_galaxy,destination):
                    raise ValueError('request id conflict')
                return self._journey(old)
            wear.assert_not_engaged(db,fleet_id)
            if origin == destination:
                raise ValueError('already at destination')
            if db.execute("SELECT 1 FROM journeys WHERE fleet=? AND state='travelling'",(fleet_id,)).fetchone():
                raise ValueError('fleet already travelling')
            lanes = self.maps.get(authenticated_galaxy, ())
            route = shortest_route(lanes,origin,destination,allowed=frozenset(allowed))
            if route is None:
                raise ValueError('no authorized route')
            duration, path = route
            if duration > 30*24*3600*1000 or len(path)>512:
                raise ValueError('route budget exceeded')
            # Existing one-hull/unfitted fleets retain their original cost. New
            # escorts travel with the flagship and consume the same route fuel.
            # Saved journey receipts keep their already charged fuel unchanged.
            fuel = ((duration+999)//1000)*(1+roster.extra_count(db,fleet_id))
            if self.economy._balance(db,authenticated_owner,'fuel') < fuel:
                raise ValueError('insufficient fuel')
            ready = self._time()+duration
            db.execute("UPDATE balances SET amount=amount-? WHERE owner=? AND resource='fuel'",(fuel,authenticated_owner))
            row = (request_id,fleet_id,authenticated_owner,authenticated_galaxy,destination,json.dumps(path),fuel,ready,'travelling')
            db.execute('INSERT INTO journeys VALUES(?,?,?,?,?,?,?,?,?)',row)
            return self._journey(row)

    def arrive(self, request_id, authenticated_owner, authenticated_galaxy):
        Economy._ids(request_id,authenticated_owner,authenticated_galaxy)
        with self.economy.transaction() as db:
            row = db.execute('SELECT * FROM journeys WHERE id=? AND owner=? AND galaxy=?',(request_id,authenticated_owner,authenticated_galaxy)).fetchone()
            if row is None:
                raise ValueError('unknown journey in authenticated scope')
            self._fleet(db,row[1],authenticated_owner,authenticated_galaxy)
            if row[8] == 'arrived':
                return self._journey(row)
            if self._time() < row[7]:
                raise ValueError('not arrived yet')
            db.execute('UPDATE fleets SET system=? WHERE id=?',(row[4],row[1]))
            db.execute("UPDATE journeys SET state='arrived' WHERE id=?",(request_id,))
            return self._journey((*row[:8],'arrived'))
