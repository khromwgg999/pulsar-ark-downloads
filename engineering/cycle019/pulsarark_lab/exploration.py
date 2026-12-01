"""Persisted first discoveries, unique per galaxy and versioned world config.
Only an authenticated server sensor/mission handler may invoke record_scan.
"""
from dataclasses import dataclass
from .universe import VERSION, generate_system, validate_system_count, MIN_GALAXY_SYSTEMS, MAX_GALAXY_SYSTEMS
from .economy import Economy

SCHEMA=f'''
CREATE TABLE IF NOT EXISTS discovery_worlds (
 galaxy TEXT PRIMARY KEY, seed TEXT NOT NULL, count INTEGER NOT NULL, generator_version INTEGER NOT NULL);
-- Additive safeguards: existing small worlds remain readable, not silently rebuilt.
CREATE TRIGGER IF NOT EXISTS discovery_world_min_insert BEFORE INSERT ON discovery_worlds
 WHEN typeof(NEW.count)<>'integer' OR NEW.count NOT BETWEEN {MIN_GALAXY_SYSTEMS} AND {MAX_GALAXY_SYSTEMS}
 BEGIN SELECT RAISE(ABORT,'invalid galaxy system count'); END;
CREATE TRIGGER IF NOT EXISTS discovery_world_append_only BEFORE UPDATE ON discovery_worlds
 WHEN NEW.galaxy<>OLD.galaxy OR NEW.seed<>OLD.seed OR NEW.generator_version<>OLD.generator_version
 OR NEW.count<OLD.count OR typeof(NEW.count)<>'integer'
 OR (NEW.count<>OLD.count AND NEW.count NOT BETWEEN {MIN_GALAXY_SYSTEMS} AND {MAX_GALAXY_SYSTEMS})
 BEGIN SELECT RAISE(ABORT,'world configuration must be append-only'); END;
CREATE TABLE IF NOT EXISTS first_discoveries (
 galaxy TEXT NOT NULL, object_id TEXT NOT NULL, player TEXT NOT NULL,
 PRIMARY KEY(galaxy,object_id));
CREATE TABLE IF NOT EXISTS player_discoveries (
 galaxy TEXT NOT NULL, object_id TEXT NOT NULL, player TEXT NOT NULL,
 PRIMARY KEY(galaxy,object_id,player));
'''

@dataclass(frozen=True)
class Discovery:
    object_id: str
    newly_discovered: bool
    first_in_galaxy: bool

class Exploration:
    def __init__(self,economy: Economy):
        self.economy=economy
        economy.install_schema(SCHEMA)

    def register_world(self,galaxy,seed,count):
        self.economy._ids(galaxy)
        generate_system(seed,0)
        validate_system_count(count)
        with self.economy.transaction() as db:
            row=db.execute('SELECT seed,count,generator_version FROM discovery_worlds WHERE galaxy=?',(galaxy,)).fetchone()
            if row and row!=(seed,count,VERSION):
                raise ValueError('existing world configuration cannot change')
            if not row: db.execute('INSERT INTO discovery_worlds VALUES(?,?,?,?)',(galaxy,seed,count,VERSION))

    def expand_world(self, galaxy, count):
        """Explicit trusted append-only expansion. Preserve all prior system IDs.
        Existing fleets, charts and territory must be reviewed before integration.
        """
        self.economy._ids(galaxy)
        validate_system_count(count)
        with self.economy.transaction() as db:
            row=db.execute('SELECT count,generator_version FROM discovery_worlds WHERE galaxy=?',(galaxy,)).fetchone()
            if not row or row[1]!=VERSION:
                raise ValueError('known current-version world required')
            if count<row[0]: raise ValueError('world cannot shrink')
            if count>row[0]: db.execute('UPDATE discovery_worlds SET count=? WHERE galaxy=?',(count,galaxy))
            return count

    def record_scan(self,galaxy,authenticated_player,system_index,planet_index=None):
        """Trusted successful scan only; permission, travel and sensor checks are external."""
        self.economy._ids(galaxy,authenticated_player)
        with self.economy.transaction() as db:
            row=db.execute('SELECT seed,count,generator_version FROM discovery_worlds WHERE galaxy=?',(galaxy,)).fetchone()
            if not row or row[2]!=VERSION or type(system_index) is not int or not 0<=system_index<row[1]:
                raise ValueError('unknown world/system')
            system=generate_system(row[0],system_index)
            if planet_index is None:
                object_id=system.id
            else:
                if type(planet_index) is not int or not 0<=planet_index<len(system.planets):
                    raise ValueError('unknown planet')
                object_id=system.planets[planet_index].id
            personal=db.execute('INSERT OR IGNORE INTO player_discoveries VALUES(?,?,?)',(galaxy,object_id,authenticated_player)).rowcount==1
            first=db.execute('INSERT OR IGNORE INTO first_discoveries VALUES(?,?,?)',(galaxy,object_id,authenticated_player)).rowcount==1
            return Discovery(object_id,personal,first)

    def known(self,galaxy,authenticated_player):
        self.economy._ids(galaxy,authenticated_player)
        with self.economy.transaction() as db:
            return tuple(row[0] for row in db.execute('SELECT object_id FROM player_discoveries WHERE galaxy=? AND player=? ORDER BY object_id',(galaxy,authenticated_player)))
