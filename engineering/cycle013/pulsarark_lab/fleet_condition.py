"""Shared persistent fleet wear and engagement locks. Laboratory rules only."""
from dataclasses import dataclass
from types import MappingProxyType

HULL_HP = MappingProxyType({'ark-scout': 100, 'ark-industrial': 160})
SCHEMA = '''
CREATE TABLE IF NOT EXISTS fleet_condition (
 fleet TEXT PRIMARY KEY NOT NULL, hull TEXT NOT NULL, hp INTEGER NOT NULL CHECK(hp>0),
 temperature INTEGER NOT NULL CHECK(temperature>=0), revision INTEGER NOT NULL CHECK(revision>=0));
CREATE TABLE IF NOT EXISTS space_encounters (
 id TEXT PRIMARY KEY NOT NULL, galaxy TEXT NOT NULL, owner TEXT NOT NULL,
 fleet TEXT NOT NULL, system TEXT NOT NULL, rules TEXT NOT NULL,
 enemy_hp INTEGER NOT NULL CHECK(enemy_hp>=0), shield INTEGER NOT NULL CHECK(shield>=0),
 revision INTEGER NOT NULL CHECK(revision>=0), state TEXT NOT NULL CHECK(state IN ('active','won','defeated','withdrawn')),
 report TEXT NOT NULL,
 UNIQUE(galaxy,owner,system));
CREATE UNIQUE INDEX IF NOT EXISTS one_space_encounter_per_fleet ON space_encounters(fleet) WHERE state='active';
CREATE TABLE IF NOT EXISTS space_encounter_requests (
 encounter TEXT NOT NULL, request TEXT NOT NULL, payload TEXT NOT NULL, response TEXT NOT NULL,
 PRIMARY KEY(encounter,request));
CREATE TABLE IF NOT EXISTS fleet_repair_requests (
 galaxy TEXT NOT NULL, owner TEXT NOT NULL, request TEXT NOT NULL, payload TEXT NOT NULL, response TEXT NOT NULL,
 PRIMARY KEY(galaxy,owner,request));
'''

@dataclass(frozen=True)
class Condition:
    hull: str
    hp: int
    temperature: int
    revision: int


def assert_not_engaged(db, fleet):
    if db.execute("SELECT 1 FROM space_encounters WHERE fleet=? AND state='active'", (fleet,)).fetchone():
        raise ValueError('fleet engaged in space encounter')


def condition(db, fleet, hull):
    if hull not in HULL_HP:
        raise ValueError('unknown hull')
    row = db.execute('SELECT hull,hp,temperature,revision FROM fleet_condition WHERE fleet=?', (fleet,)).fetchone()
    if row is None:
        # Pre-013 saves receive their initial condition lazily, without changing
        # fleet ownership, fittings, or resources.
        return Condition(hull, HULL_HP[hull], 0, 0)
    if row[0] != hull or not 1 <= row[1] <= HULL_HP[hull]:
        raise ValueError('inconsistent fleet condition')
    return Condition(*row)


def save(db, fleet, hull, hp, temperature, revision):
    if not 1 <= hp <= HULL_HP[hull] or temperature < 0 or revision < 0:
        raise ValueError('invalid condition')
    db.execute('''INSERT INTO fleet_condition VALUES(?,?,?,?,?) ON CONFLICT(fleet)
        DO UPDATE SET hull=excluded.hull,hp=excluded.hp,temperature=excluded.temperature,revision=excluded.revision''',
        (fleet, hull, hp, temperature, revision))
