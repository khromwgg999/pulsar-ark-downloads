"""Conservative colony policy for the trusted simulation, not wall-clock timers.
Existing ownership is grandfathered; these rules constrain new AI settlement.
"""
from types import MappingProxyType

COLONY_LIMITS = MappingProxyType({'scientist': 2, 'merchant': 2,
                                  'expansionist': 3, 'guardian': 2})
EXPANSION_INTERVAL = 12
EXPANSION_COST = 160
MAX_NEW_COLONIES_PER_TICK = 1
MAX_INFRASTRUCTURE = 3


def world_colony_limit(android_count: int) -> int:
    """Average at most two colonies per android, including initial colonies."""
    if type(android_count) is not int or not 0 <= android_count <= 50:
        raise ValueError('invalid android population')
    return 2 * android_count


def can_expand(style: str, owned: int, next_turn: int, last_expansion: int) -> bool:
    return (owned < COLONY_LIMITS[style]
            and next_turn - last_expansion >= EXPANSION_INTERVAL)


def infrastructure_cost(level: int) -> int:
    if type(level) is not int or not 0 <= level < MAX_INFRASTRUCTURE:
        raise ValueError('maximum or invalid infrastructure level')
    return 70 + 50 * level
