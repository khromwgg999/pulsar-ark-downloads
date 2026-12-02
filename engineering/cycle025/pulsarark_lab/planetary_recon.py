"""Bounded, observer-specific reconnaissance for opt-in ground ruleset 8.

Only the trusted tick samples observations. Reads never create knowledge and
remembered identities are not looked up in the hidden world. A lost contact is
forgotten after its complete old footprint is seen empty or after 120 ticks;
neither a hidden move nor an unseen death is evidence that clears it.
"""
from . import planetary_spatial as spatial

MEMORY_TICKS = 120
MAX_CONTACTS = 256
FIELDS = frozenset(('id', 'side', 'kind', 'pos', 'footprint', 'last_seen_tick'))


def observed_cells(op, side):
    """The same Manhattan footprint/sight model as Operation.visible()."""
    from .planetary_operations import SIDES, UNITS
    if side not in SIDES:
        raise ValueError('unknown side')
    cells = set()
    for entity in op.entities.values():
        if entity.side != side:
            continue
        reach = op.unit_values(entity.side,entity.kind)[5] if entity.kind in UNITS else 4
        for x, y in spatial.cells(op, entity):
            for dx in range(-reach, reach + 1):
                remaining = reach - abs(dx)
                for dy in range(-remaining, remaining + 1):
                    pos = (x + dx, y + dy)
                    if op._inside(pos):
                        cells.add(pos)
    return cells


def _footprint(record):
    x, y = record['pos']
    width, height = record['footprint']
    return ((x + dx, y + dy) for dx in range(width) for dy in range(height))


def _expired_or_checked(op, record, cells):
    return (op.tick - record['last_seen_tick'] > MEMORY_TICKS
            or all(pos in cells for pos in _footprint(record)))


def refresh(op):
    """Sample both sides at a trusted phase boundary, independent of polling."""
    from .planetary_operations import SIDES
    for side in SIDES:
        visible = op.visible(side)
        cells = observed_cells(op, side)
        memory = op.recon_contacts[side]
        for uid, record in list(memory.items()):
            if uid not in visible and _expired_or_checked(op, record, cells):
                del memory[uid]
        for entity in op.entities.values():
            if entity.side == side or entity.id not in visible:
                continue
            memory[entity.id] = {
                'id': entity.id, 'side': entity.side, 'kind': entity.kind,
                'pos': tuple(entity.pos),
                'footprint': tuple(spatial.dimensions(op, entity.kind)),
                'last_seen_tick': op.tick,
            }
        # A long-running match may create more identities than its live cap.
        # Keep the freshest observations; ties use only saved public geometry.
        excess = len(memory) - MAX_CONTACTS
        if excess > 0:
            oldest = sorted(memory, key=lambda uid: (
                memory[uid]['last_seen_tick'], memory[uid]['pos'],
                memory[uid]['kind'], uid))
            for uid in oldest[:excess]:
                del memory[uid]


def witnessed_destruction(op, uid, visibility):
    """Forget a death only for observers that could see the combat snapshot."""
    for side, known in visibility.items():
        if uid in known:
            op.recon_contacts[side].pop(uid, None)


def contacts(op, side):
    """Fresh copies of stale observations, never live enemy fields or HP."""
    from .planetary_operations import SIDES
    if side not in SIDES:
        raise ValueError('unknown side')
    visible = op.visible(side)
    cells = observed_cells(op, side)
    result = []
    for uid, record in sorted(op.recon_contacts[side].items()):
        if uid in visible or _expired_or_checked(op, record, cells):
            continue
        result.append({**record, 'pos': tuple(record['pos']),
                       'footprint': tuple(record['footprint']),
                       'age_ticks': op.tick - record['last_seen_tick']})
    return result


def validate_saved(op, data):
    """Validate historical facts without requiring the target to still exist."""
    from .planetary_operations import SIDES, UNITS, BUILDINGS
    if not isinstance(data, dict) or set(data) != set(SIDES):
        raise ValueError('invalid saved reconnaissance sides')
    restored = {}
    for side in SIDES:
        memory = data[side]
        if not isinstance(memory, dict) or len(memory) > MAX_CONTACTS:
            raise ValueError('invalid saved reconnaissance size')
        restored[side] = {}
        for uid, record in memory.items():
            if (not isinstance(uid, str) or not 0 < len(uid) <= 128
                    or not isinstance(record, dict) or set(record) != FIELDS
                    or record['id'] != uid
                    or not isinstance(record['side'], str)
                    or record['side'] not in SIDES or record['side'] == side
                    or not isinstance(record['kind'], str)
                    or record['kind'] not in (*UNITS, *BUILDINGS)
                    or not isinstance(record['pos'], (list, tuple))
                    or not op._inside(tuple(record['pos']))
                    or not isinstance(record['footprint'], (list, tuple))
                    or len(record['footprint']) != 2
                    or any(type(v) is not int for v in record['footprint'])
                    or tuple(record['footprint']) != spatial.dimensions(op, record['kind'])
                    or type(record['last_seen_tick']) is not int
                    or not 0 <= record['last_seen_tick'] <= op.tick
                    or op.tick - record['last_seen_tick'] > MEMORY_TICKS):
                raise ValueError('invalid saved reconnaissance contact')
            if any(not op._inside(pos) or pos in op.blocked for pos in _footprint(record)):
                raise ValueError('invalid saved reconnaissance footprint')
            # Ownership/kind are immutable identities, positions and presence
            # are historical. In particular, an unseen destroyed entity is OK.
            current = op.entities.get(uid)
            if current and (current.side != record['side'] or current.kind != record['kind']):
                raise ValueError('invalid saved reconnaissance identity')
            restored[side][uid] = {**record, 'pos': tuple(record['pos']),
                                   'footprint': tuple(record['footprint'])}
    return restored
