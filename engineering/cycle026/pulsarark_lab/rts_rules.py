"""Server-owned combined-arms rules for the opt-in planetary RTS ruleset 2.

These deliberately small fictional counters are the first foundation for
readable unit roles, not a finished faction roster or production balance.
All arithmetic is integer and independent of rendering/client requests.
"""
from dataclasses import dataclass
from types import MappingProxyType

VERSION = 2
CARGO_VERSION = 3
TACTICAL_VERSION = 4
SPATIAL_VERSION = 5
TRAFFIC_VERSION = 6
# Version 7 belongs to the reported but unavailable cycle 021. Do not decode
# or claim its economic-outcome semantics without recovering those sources.
RECON_VERSION = 8
ENDGAME_VERSION = 9
WORLD_VERSION = 10
SUPPORTED = (1, VERSION, CARGO_VERSION, TACTICAL_VERSION, SPATIAL_VERSION, TRAFFIC_VERSION, RECON_VERSION, ENDGAME_VERSION, WORLD_VERSION)


@dataclass(frozen=True)
class UnitRole:
    role: str
    armor: str
    weapon: str
    base_damage: int


UNITS = MappingProxyType({
    'scout': UnitRole('recon_anti_light', 'light', 'suppression', 8),
    'rover': UnitRole('anti_armor', 'armored', 'penetrator', 18),
    'warden': UnitRole('siege', 'armored', 'siege', 26),
    'harvester': UnitRole('civilian_economy', 'light', 'unarmed', 0),
})
ARMOR = MappingProxyType({
    **{kind: spec.armor for kind, spec in UNITS.items()},
    'hq': 'structure', 'generator': 'structure',
    'refinery': 'structure', 'factory': 'structure',
})
# Weapon effectiveness in integer percent. Rounding is floor, with no bonus
# from player/AI identity. Every armed weapon deals at least one damage.
EFFECTIVENESS = MappingProxyType({
    'suppression': MappingProxyType({'light': 175, 'armored': 50, 'structure': 25}),
    'penetrator': MappingProxyType({'light': 75, 'armored': 150, 'structure': 75}),
    'siege': MappingProxyType({'light': 50, 'armored': 75, 'structure': 175}),
    'unarmed': MappingProxyType({'light': 0, 'armored': 0, 'structure': 0}),
})
BUILD_REQUIREMENTS = MappingProxyType({
    'hq': (), 'generator': ('hq',), 'refinery': ('generator',), 'factory': ('refinery',),
})
BUILD_TICKS = MappingProxyType({'hq': 0, 'generator': 2, 'refinery': 3, 'factory': 4})
NAMES = MappingProxyType({'scout':'Разведчик','rover':'Бронебойная машина','warden':'Осадная машина',
                          'harvester':'Добытчик','hq':'Командный центр','generator':'Генератор',
                          'refinery':'Перерабатывающий комплекс','factory':'Завод техники'})


def validate_version(version):
    if type(version) is not int or version not in SUPPORTED:
        raise ValueError('unsupported RTS ruleset')
    return version


def damage(attacker_kind, target_kind):
    """Damage of one server-resolved shot, never supplied by a client."""
    if (not isinstance(attacker_kind, str) or attacker_kind not in UNITS
            or not isinstance(target_kind, str) or target_kind not in ARMOR):
        raise ValueError('unknown combat catalogue kind')
    spec = UNITS[attacker_kind]
    if spec.base_damage == 0:
        return 0
    return max(1, spec.base_damage * EFFECTIVENESS[spec.weapon][ARMOR[target_kind]] // 100)


def damage_table(attacker_kind):
    """Public catalogue counters for all known target classes, no entity data."""
    if not isinstance(attacker_kind, str) or attacker_kind not in UNITS:
        raise ValueError('unknown combat catalogue kind')
    spec = UNITS[attacker_kind]
    return {armor: max(1, spec.base_damage * percent // 100) if spec.base_damage else 0
            for armor, percent in EFFECTIVENESS[spec.weapon].items()}
