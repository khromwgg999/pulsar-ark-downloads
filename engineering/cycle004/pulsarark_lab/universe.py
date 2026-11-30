"""Versioned synthetic star-system generation. Not an astronomical catalogue."""
from dataclasses import dataclass, asdict
import hashlib
import json
from math import isqrt

VERSION = 1
MIN_GALAXY_SYSTEMS = 300
MAX_GALAXY_SYSTEMS = 1_000_000  # existing procedural index limit
MAX_CATALOG_EXPORT = 10_000  # offline export budget, not the game population limit
AU_KM = 149_597_871
CLASSES = (('M', 70, 80, 600), ('K', 15, 600, 900), ('G', 9, 900, 1100),
           ('F', 4, 1100, 1400), ('A', 2, 1400, 2300))


def _hash(*parts):
    return int.from_bytes(hashlib.sha256(json.dumps(parts, separators=(',', ':'), ensure_ascii=False).encode()).digest()[:8], 'big')


def _rand(key, field, lo, hi):
    return lo + _hash(VERSION, key, field) % (hi - lo + 1)


@dataclass(frozen=True)
class Planet:
    id: str
    orbit_km: int
    radius_km: int
    kind: str
    eccentricity_ppm: int
    resource_index: int


@dataclass(frozen=True)
class System:
    id: str
    spectral_class: str
    star_mass_milli_solar: int
    position: tuple[int, int, int]  # synthetic galactic map units
    planets: tuple[Planet, ...]
    anomaly: str


def generate_system(seed: str, index: int) -> System:
    if not isinstance(seed, str) or not seed or len(seed) > 128 or type(index) is not int or not 0 <= index < 1_000_000:
        raise ValueError('invalid seed/index')
    key = (seed, index)
    sid = 's1-' + hashlib.sha256(json.dumps(key, separators=(',', ':')).encode()).hexdigest()[:24]
    roll = _rand(key, 'class', 0, 99)
    for spec, weight, lo, hi in CLASSES:
        if roll < weight:
            break
        roll -= weight
    mass = _rand(key, 'mass', lo, hi)
    orbit = _rand(key, 'inner_km', 9_000_000, 55_000_000)
    planets = []
    for n in range(_rand(key, 'count', 2, 8)):
        pk = (key, n)
        orbit = orbit * _rand(pk, 'spacing', 1450, 2100) // 1000
        # Moderate eccentricity + geometric spacing avoid intersecting radial bands.
        ecc = _rand(pk, 'eccentricity', 0, 110_000)
        snow = orbit > 3 * AU_KM * mass // 1000
        kind = ('ice', 'gas', 'rocky')[_rand(pk, 'kind', 0, 2)] if snow else 'rocky'
        radius = _rand(pk, 'radius', 22_000, 72_000) if kind == 'gas' else _rand(pk, 'radius', 1_800, 12_000)
        planets.append(Planet(f'{sid}-p{n}', orbit, radius, kind, ecc, _rand(pk, 'resource', 1, 100)))
    pos = tuple(_rand(key, f'axis-{i}', -10_000, 10_000) for i in range(3))
    anomaly = ('none', 'none', 'none', 'signal', 'relic', 'ion_cloud')[_rand(key, 'anomaly', 0, 5)]
    return System(sid, spec, mass, pos, tuple(planets), anomaly)


def validate_system_count(count: int) -> int:
    if type(count) is not int or not MIN_GALAXY_SYSTEMS <= count <= MAX_GALAXY_SYSTEMS:
        raise ValueError(f'world must contain {MIN_GALAXY_SYSTEMS} to {MAX_GALAXY_SYSTEMS} systems')
    return count


def export_galaxy(seed: str, count: int = MIN_GALAXY_SYSTEMS):
    validate_system_count(count)
    if count > MAX_CATALOG_EXPORT:
        raise ValueError('count outside offline export budget')
    return {'version': VERSION, 'seed': seed, 'units': {'position': 'map_units', 'orbit': 'km', 'eccentricity': 'ppm'},
            'systems': [asdict(generate_system(seed, i)) for i in range(count)]}
