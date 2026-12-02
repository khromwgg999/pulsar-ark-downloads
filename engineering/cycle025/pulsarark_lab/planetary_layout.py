"""Ruleset-6 deployment, central objective geometry and spatial ordering.

Coordinates are integer grid cells. Rectangular entity positions are top-left
anchors, so rotating an anchor must include the footprint dimensions. Public
layout functions do not inspect entities, vision, resource amounts or orders.
The v6 objective geometry is authoritative by ruleset and size; the historical
``op.objective`` point remains the authority only for rulesets 1 through 5.
"""
from . import rts_rules

SIDES = ('human', 'android')


def _size(size):
    if type(size) is not int or not 12 <= size <= 192:
        raise ValueError('invalid map size')
    return size


def _point(pos):
    if (not isinstance(pos, (tuple, list)) or len(pos) != 2
            or any(type(value) is not int for value in pos)):
        raise ValueError('invalid grid position')
    return tuple(pos)


def _neighbors(pos):
    x, y = pos
    return ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))


def mirror(size, pos, dimensions=(1, 1)):
    """Rotate an in-bounds rectangular footprint by 180 degrees."""
    _size(size)
    x, y = _point(pos)
    width, height = _point(dimensions)
    if (width < 1 or height < 1 or x < 0 or y < 0
            or x + width > size or y + height > size):
        raise ValueError('footprint outside map')
    return size - width - x, size - height - y


def initial_starts(size):
    """Two interchangeable starting sectors for 2-by-2 headquarters."""
    _size(size)
    return {'human': (1, 1), 'android': (size - 3, size - 3)}


def objective_core(size):
    """Central 2-by-2 cells on even maps, one central cell on odd maps."""
    _size(size)
    axis = ((size - 1) // 2, size // 2)
    return tuple(sorted({(x, y) for x in axis for y in axis}))


def capture_cells(size):
    """Core plus its cardinal radius-one border (12 even / 5 odd cells)."""
    core = objective_core(size)
    cells = set(core)
    cells.update(neighbor for pos in core for neighbor in _neighbors(pos))
    return tuple(sorted(pos for pos in cells
                        if 0 <= pos[0] < size and 0 <= pos[1] < size))


def initial_deposits(size):
    """Mirrored home and contested resources, with the historical total 460.

    This function is for a new operation only. Restore must retain saved
    deposit locations and amounts instead of regenerating this catalogue.
    """
    _size(size)
    home = (3, 3)
    contested = (size // 2 - 3, size // 2)
    return {home: 180, mirror(size, home): 180,
            contested: 50, mirror(size, contested): 50}


def validate_deployment(op, data):
    """Return an independent validated assignment of the two initial sectors.

    Both the standard and exchanged assignment are valid. Arbitrary spawns,
    duplicate sectors, extra sides and bool/float coordinates are rejected.
    No operation or caller data is mutated.
    """
    choices = set(initial_starts(op.size).values())
    if not isinstance(data, dict) or set(data) != set(SIDES):
        raise ValueError('invalid deployment sides')
    result = {}
    for side in SIDES:
        pos = _point(data[side])
        if not (0 <= pos[0] <= op.size - 2 and 0 <= pos[1] <= op.size - 2):
            raise ValueError('deployment outside map')
        if pos not in choices:
            raise ValueError('deployment must use an initial sector')
        result[side] = pos
    if len(set(result.values())) != 2:
        raise ValueError('deployment sectors must be distinct')
    return result


def local_key(op, side, pos, kind=None):
    """Compare positions in the frame of this side's physical starting sector.

    V1-v5 keep global coordinates. V6 maps the south-east sector to the
    north-west frame; an exchanged deployment therefore exchanges frames as
    well. Buildings use their top-left footprint anchors, not point rotation.
    """
    pos = _point(pos)
    if side not in SIDES:
        raise ValueError('unknown side')
    if op.ruleset < rts_rules.TRAFFIC_VERSION:
        return pos
    starts = validate_deployment(op, op.starts)
    if starts[side] == (1, 1):
        return pos
    from .planetary_spatial import dimensions as entity_dimensions
    width, height = (1, 1) if kind is None else entity_dimensions(op, kind)
    # Ordering may happen before a path planner filters boundary neighbours.
    # Unlike mirror(), this key is not a placement/bounds validation API.
    return op.size - width - pos[0], op.size - height - pos[1]


def turn_key(op, pos):
    """Rotate the directional tie-break once per tick, repeating every four.

    This key depends only on public map size, tick and the supplied position.
    It carries no side/ID or hidden-occupancy preference.
    """
    _size(op.size)
    x, y = _point(pos)
    if not (0 <= x < op.size and 0 <= y < op.size):
        raise ValueError('position outside map')
    if type(op.tick) is not int or op.tick < 0:
        raise ValueError('invalid tick')
    last = op.size - 1
    return ((x, y), (y, last - x),
            (last - x, last - y), (last - y, x))[op.tick % 4]


def objective_cells(op):
    """Authoritative objective core, retaining the legacy saved point."""
    if op.ruleset < rts_rules.TRAFFIC_VERSION:
        return (op.objective,)
    return objective_core(op.size)


def zone_cells(op):
    """Authoritative capture cells; legacy preserves its original cross."""
    if op.ruleset < rts_rules.TRAFFIC_VERSION:
        return (op.objective, *_neighbors(op.objective))
    return capture_cells(op.size)


def distance_to_objective(op, pos):
    """Manhattan distance to the nearest objective-core cell."""
    x, y = _point(pos)
    return min(abs(x - target[0]) + abs(y - target[1])
               for target in objective_cells(op))


def in_capture_zone(op, pos):
    return distance_to_objective(op, pos) <= 1
