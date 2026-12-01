"""Owned squadron inventory and same-system shipyard service, reference lab.

The original hull is retained as flagship. New escorts are paid for explicitly;
no old fleet, condition, fitting, encounter, receipt or journey is rewritten.
Commission/refit is immediate like the existing laboratory fitting service.
"""
from hashlib import sha256
import json
from .economy import Economy
from .fleet import SCHEMA as FLEET_SCHEMA
from .fleet_fitting import SCHEMA as FIT_SCHEMA, HULL_COST, MODULE_COST
from .orbital_stations import shipyard_system
from .ship_systems import fit_ship, simulate
from . import fleet_condition as wear
from . import fleet_roster_state as roster

REPAIR_CREDITS_PER_HP = 2


def _json(value):
    return json.dumps(value, separators=(',', ':'), sort_keys=True)


class FleetRoster:
    def __init__(self, economy):
        self.e = economy
        self.e.install_schema(FLEET_SCHEMA + FIT_SCHEMA + wear.SCHEMA + roster.SCHEMA)

    @staticmethod
    def _fleet(db, galaxy, owner, fleet):
        row = db.execute('SELECT system FROM fleets WHERE id=? AND galaxy=? AND owner=?',
                         (fleet, galaxy, owner)).fetchone()
        if row is None:
            raise ValueError('unknown fleet in authenticated scope')
        return row[0]

    @staticmethod
    def _service(db, galaxy, owner, fleet, body, system):
        wear.assert_not_engaged(db, fleet)
        if db.execute("SELECT 1 FROM journeys WHERE fleet=? AND state='travelling'", (fleet,)).fetchone():
            raise ValueError('fleet travelling')
        if system != shipyard_system(db, galaxy, owner, body):
            raise ValueError('fleet not in shipyard system')

    @staticmethod
    def _revision(value):
        if type(value) is not int or value < 0:
            raise ValueError('invalid revision')

    @staticmethod
    def _fit(hull, slots):
        Economy._ids(hull)
        if (not isinstance(slots, (list, tuple)) or len(slots) > 8
                or any(s is not None and not isinstance(s, str) for s in slots)):
            raise ValueError('invalid module slots')
        slots = tuple(slots)
        fit_ship(hull, slots)
        return slots

    @staticmethod
    def _entry(ship):
        telemetry = simulate(fit_ship(ship.hull, ship.slots), ship.temperature)
        return {'id': ship.id, 'hull': ship.hull, 'slots': list(ship.slots),
                'flagship': ship.flagship, 'fitting_revision': ship.fitting_revision,
                'condition': {'hp': ship.hp, 'max_hp': wear.HULL_HP[ship.hull],
                              'temperature': ship.temperature, 'revision': ship.condition_revision},
                'power_generation': telemetry.generation, 'power_consumption': telemetry.consumption,
                'offline_slots': list(telemetry.offline)}

    @staticmethod
    def _ship(db, fleet, ship_id):
        ship = next((s for s in roster.members(db, fleet) if s.id == ship_id), None)
        if ship is None:
            raise ValueError('unknown ship in fleet')
        return ship

    @staticmethod
    def _receipt(db, galaxy, owner, request, payload):
        row = db.execute('SELECT payload,response FROM fleet_roster_requests '
                         'WHERE galaxy=? AND owner=? AND request=?', (galaxy, owner, request)).fetchone()
        if row:
            if row[0] != payload:
                raise ValueError('roster request conflict')
            return json.loads(row[1])
        return None

    @staticmethod
    def _record(db, galaxy, owner, request, payload, result):
        db.execute('INSERT INTO fleet_roster_requests VALUES(?,?,?,?,?)',
                   (galaxy, owner, request, payload, _json(result)))
        return result

    def _charge(self, db, owner, resource, amount):
        if self.e._balance(db, owner, resource) < amount:
            raise ValueError('insufficient ' + resource)
        if amount:
            db.execute('UPDATE balances SET amount=amount-? WHERE owner=? AND resource=?',
                       (amount, owner, resource))

    def view(self, galaxy, owner, fleet):
        Economy._ids(galaxy, owner, fleet)
        with self.e.transaction() as db:
            self._fleet(db, galaxy, owner, fleet)
            ships = roster.members(db, fleet) if roster.count(db, fleet) else ()
            return {'fleet': fleet, 'revision': roster.revision(db, fleet),
                    'max_ships': roster.MAX_SHIPS, 'ships': [self._entry(s) for s in ships]}

    def commission(self, galaxy, owner, fleet, body, request, revision, hull, slots):
        """Buy one complete escort. Revision fences composition, not combat HP."""
        Economy._ids(galaxy, owner, fleet, body, request)
        self._revision(revision)
        slots = self._fit(hull, slots)
        payload = _json(['commission', fleet, body, revision, hull, slots])
        with self.e.transaction() as db:
            system = self._fleet(db, galaxy, owner, fleet)
            old = self._receipt(db, galaxy, owner, request, payload)
            if old is not None:
                return old
            self._service(db, galaxy, owner, fleet, body, system)
            members = roster.members(db, fleet)
            if roster.revision(db, fleet) != revision:
                raise ValueError('stale roster revision')
            if len(members) >= roster.MAX_SHIPS:
                raise ValueError('fleet capacity reached')
            cost = HULL_COST[hull] + sum(MODULE_COST[x] for x in slots if x is not None)
            self._charge(db, owner, 'ore', cost)
            ship_id = 'escort-' + sha256(_json([galaxy, owner, fleet, request]).encode()).hexdigest()[:32]
            db.execute('INSERT INTO fleet_ships VALUES(?,?,?,?,1,?,0,0)',
                       (ship_id, fleet, hull, _json(slots), wear.HULL_HP[hull]))
            new = roster.bump(db, fleet)
            result = {'fleet': fleet, 'ship': self._entry(self._ship(db, fleet, ship_id)),
                      'revision': new, 'cost': cost}
            return self._record(db, galaxy, owner, request, payload, result)

    def refit_ship(self, galaxy, owner, fleet, ship_id, body, request, revision, hull, slots):
        """Refit one intact ship; the old flagship service remains compatible."""
        Economy._ids(galaxy, owner, fleet, ship_id, body, request)
        self._revision(revision)
        slots = self._fit(hull, slots)
        payload = _json(['refit', fleet, ship_id, body, revision, hull, slots])
        with self.e.transaction() as db:
            system = self._fleet(db, galaxy, owner, fleet)
            old = self._receipt(db, galaxy, owner, request, payload)
            if old is not None:
                return old
            self._service(db, galaxy, owner, fleet, body, system)
            ship = self._ship(db, fleet, ship_id)
            if revision != ship.fitting_revision:
                raise ValueError('stale fitting revision')
            if ship.hull == hull and ship.slots == slots:
                raise ValueError('fit unchanged')
            if ship.hp < wear.HULL_HP[ship.hull]:
                raise ValueError('repair damaged hull before refit')
            cost = HULL_COST[hull] + sum(MODULE_COST[x] for x in slots if x is not None)
            self._charge(db, owner, 'ore', cost)
            if ship.flagship:
                db.execute('UPDATE fleet_fittings SET hull=?,slots=?,revision=? WHERE fleet=?',
                           (hull, _json(slots), revision + 1, fleet))
                wear.save(db, fleet, hull, wear.HULL_HP[hull], 0, ship.condition_revision + 1)
            else:
                db.execute('''UPDATE fleet_ships SET hull=?,slots=?,fitting_revision=?,hp=?,temperature=0,
                    condition_revision=? WHERE id=? AND fleet=?''',
                    (hull, _json(slots), revision + 1, wear.HULL_HP[hull], ship.condition_revision + 1, ship_id, fleet))
            result = {'fleet': fleet, 'ship': self._entry(self._ship(db, fleet, ship_id)), 'cost': cost}
            return self._record(db, galaxy, owner, request, payload, result)

    def repair_ship(self, galaxy, owner, fleet, ship_id, body, request, revision):
        """Repair one selected ship at the owned active local yard, at normal cost."""
        Economy._ids(galaxy, owner, fleet, ship_id, body, request)
        self._revision(revision)
        payload = _json(['repair', fleet, ship_id, body, revision])
        with self.e.transaction() as db:
            system = self._fleet(db, galaxy, owner, fleet)
            old = self._receipt(db, galaxy, owner, request, payload)
            if old is not None:
                return old
            self._service(db, galaxy, owner, fleet, body, system)
            ship = self._ship(db, fleet, ship_id)
            if revision != ship.condition_revision:
                raise ValueError('stale condition revision')
            missing = wear.HULL_HP[ship.hull] - ship.hp
            if not missing and not ship.temperature:
                raise ValueError('no repair needed')
            cost = missing * REPAIR_CREDITS_PER_HP
            self._charge(db, owner, 'credits', cost)
            roster.save_condition(db, fleet, ship, wear.HULL_HP[ship.hull], 0)
            result = {'fleet': fleet, 'ship': self._entry(self._ship(db, fleet, ship_id)), 'cost': cost}
            return self._record(db, galaxy, owner, request, payload, result)
