"""Additive squadron state. The original fleet hull remains the flagship.

Helpers run inside an existing authoritative transaction. No data migration,
free ship grants, resource writes, or implicit changes on reads.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
from . import fleet_condition as wear
from .ship_systems import HULLS, fit_ship

MAX_SHIPS = 8
SCHEMA = '''
CREATE TABLE IF NOT EXISTS fleet_rosters (
 fleet TEXT PRIMARY KEY NOT NULL, revision INTEGER NOT NULL CHECK(revision>=0));
CREATE TABLE IF NOT EXISTS fleet_ships (
 id TEXT PRIMARY KEY NOT NULL, fleet TEXT NOT NULL, hull TEXT NOT NULL,
 slots TEXT NOT NULL, fitting_revision INTEGER NOT NULL CHECK(fitting_revision>0),
 hp INTEGER NOT NULL CHECK(hp>0), temperature INTEGER NOT NULL CHECK(temperature>=0),
 condition_revision INTEGER NOT NULL CHECK(condition_revision>=0));
CREATE INDEX IF NOT EXISTS fleet_ship_members ON fleet_ships(fleet,id);
CREATE TABLE IF NOT EXISTS fleet_roster_requests (
 galaxy TEXT NOT NULL, owner TEXT NOT NULL, request TEXT NOT NULL,
 payload TEXT NOT NULL, response TEXT NOT NULL, PRIMARY KEY(galaxy,owner,request));
'''


@dataclass(frozen=True)
class Ship:
    id: str
    hull: str
    slots: tuple[str | None, ...]
    hp: int
    temperature: int
    condition_revision: int
    fitting_revision: int
    flagship: bool


def flagship_id(fleet):
    return 'flagship-' + sha256(fleet.encode()).hexdigest()[:32]


def revision(db, fleet):
    row = db.execute('SELECT revision FROM fleet_rosters WHERE fleet=?', (fleet,)).fetchone()
    return row[0] if row else 0


def bump(db, fleet):
    new = revision(db, fleet) + 1
    db.execute('''INSERT INTO fleet_rosters VALUES(?,?) ON CONFLICT(fleet)
        DO UPDATE SET revision=excluded.revision''', (fleet, new))
    return new


def extra_count(db, fleet):
    return db.execute('SELECT count(*) FROM fleet_ships WHERE fleet=?', (fleet,)).fetchone()[0]


def count(db, fleet):
    flagship = db.execute('SELECT 1 FROM fleet_fittings WHERE fleet=?', (fleet,)).fetchone()
    return int(flagship is not None) + extra_count(db, fleet)


def members(db, fleet):
    row = db.execute('SELECT hull,slots,revision FROM fleet_fittings WHERE fleet=?', (fleet,)).fetchone()
    if row is None:
        raise ValueError('ship fitting required')
    condition = wear.condition(db, fleet, row[0])
    ships = [Ship(flagship_id(fleet), row[0], tuple(json.loads(row[1])), condition.hp,
                  condition.temperature, condition.revision, row[2], True)]
    for sid, hull, slots, fit_revision, hp, temperature, condition_revision in db.execute(
            'SELECT id,hull,slots,fitting_revision,hp,temperature,condition_revision '
            'FROM fleet_ships WHERE fleet=? ORDER BY id', (fleet,)):
        ships.append(Ship(sid, hull, tuple(json.loads(slots)), hp, temperature,
                          condition_revision, fit_revision, False))
    if len(ships) > MAX_SHIPS:
        raise ValueError('fleet capacity exceeded')
    for ship in ships:
        fit_ship(ship.hull, ship.slots)
        if not 1 <= ship.hp <= wear.HULL_HP[ship.hull] or not 0 <= ship.temperature <= HULLS[ship.hull].heat_limit * 2:
            raise ValueError('inconsistent ship condition')
    return tuple(ships)


def save_condition(db, fleet, ship, hp, temperature):
    if (type(hp) is not int or not 1 <= hp <= wear.HULL_HP[ship.hull]
            or type(temperature) is not int or not 0 <= temperature <= HULLS[ship.hull].heat_limit * 2):
        raise ValueError('invalid ship condition')
    if ship.flagship:
        if ship.id != flagship_id(fleet):
            raise ValueError('ship not in fleet')
        wear.save(db, fleet, ship.hull, hp, temperature, ship.condition_revision + 1)
    else:
        changed = db.execute('''UPDATE fleet_ships SET hp=?,temperature=?,condition_revision=?
            WHERE id=? AND fleet=? AND hull=? AND condition_revision=?''',
            (hp, temperature, ship.condition_revision + 1, ship.id, fleet, ship.hull, ship.condition_revision)).rowcount
        if changed != 1:
            raise ValueError('stale ship condition')
