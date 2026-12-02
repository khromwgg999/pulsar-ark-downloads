"""Authored procedural surface districts for opt-in RTS ruleset 10.

Terrain, neutral scenery and infrastructure are public static map data. They
never contain a side, hidden unit, HP, economy or order. Generation is only for
new operations: checkpoints retain the exact tiles, roads and objects. Roads
are spatial connections, without an invented speed or power-transfer bonus.
"""
from collections import deque
from copy import deepcopy
from hashlib import sha256
import json
import math

VERSION = 1
SIZES = (64, 96, 128, 192)
DEFAULT_SIZE = 128
PALETTE = ('grass', 'soil', 'sand', 'basalt', 'ice', 'concrete', 'metal',
           'water', 'lava', 'regolith')
MATERIAL = {kind: index for index, kind in enumerate(PALETTE)}
PROFILES = ('earthlike_valley', 'desert_badlands', 'volcanic_caldera',
            'ice_shelf', 'ocean_platform', 'lunar_crater')
COMPATIBLE = {
    'rocky': ('earthlike_valley', 'desert_badlands', 'volcanic_caldera', 'lunar_crater'),
    'ice': ('ice_shelf',), 'volcanic': ('volcanic_caldera',),
    'ocean': ('ocean_platform',), 'moon': ('lunar_crater',),
    'asteroid': ('lunar_crater',),
}
PROP_KINDS = frozenset(('tree_broadleaf', 'tree_conifer', 'shrub', 'boulder',
                        'basalt_spire', 'ice_spire', 'container', 'antenna',
                        'ruin', 'habitat'))
LANDMARK_KINDS = frozenset(('gateway', 'settlement', 'relay', 'industrial_site',
                            'extraction_site'))
LINK_KINDS = frozenset(('arterial', 'supply', 'utility'))
MAX_PROPS = 4096
_FIELDS = {'version', 'body_id', 'body_kind', 'profile_id', 'seed', 'size',
           'tiles', 'palette', 'roads', 'props', 'landmarks', 'links', 'digest'}


def digest(data):
    """Content identity over the saved contract, excluding its own digest."""
    value = {key: item for key, item in data.items() if key != 'digest'}
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _number(seed, label, *values):
    value = ':'.join((seed, label, *(str(v) for v in values)))
    return int.from_bytes(sha256(value.encode()).digest()[:8], 'big')


def _point(value, size):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or any(type(v) is not int or not 0 <= v < size for v in value)):
        raise ValueError('invalid surface map position')
    return tuple(value)


def _neighbours(pos):
    x, y = pos
    return ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))


def _inside(pos, size):
    return 0 <= pos[0] < size and 0 <= pos[1] < size


def _square(pos, radius, size):
    x, y = pos
    return ((a, b) for a in range(max(0, x - radius), min(size, x + radius + 1))
            for b in range(max(0, y - radius), min(size, y + radius + 1)))


def _line(start, end):
    """A deterministic four-neighbour staircase with no diagonal gap."""
    x, y = start
    result = [(x, y)]
    dx, dy = abs(end[0] - x), abs(end[1] - y)
    sx, sy = (1 if end[0] >= x else -1), (1 if end[1] >= y else -1)
    ix = iy = 0
    while ix < dx or iy < dy:
        if ix < dx and (iy == dy or (ix + 1) * max(1, dy) <= (iy + 1) * max(1, dx)):
            x += sx
            ix += 1
        else:
            y += sy
            iy += 1
        result.append((x, y))
    return result


def _path(points):
    result = [tuple(points[0])]
    for point in points[1:]:
        result.extend(_line(result[-1], tuple(point))[1:])
    return result


def _field(seed, label, size, span):
    """Integer bilinear macro-noise: clusters, not unrelated random cells."""
    count = size // span + 2
    lattice = [[_number(seed, label, x, y) % 1000 for x in range(count)]
               for y in range(count)]
    result = []
    for y in range(size):
        gy, fy = divmod(y, span)
        row = []
        for x in range(size):
            gx, fx = divmod(x, span)
            top = lattice[gy][gx] * (span - fx) + lattice[gy][gx + 1] * fx
            bottom = lattice[gy + 1][gx] * (span - fx) + lattice[gy + 1][gx + 1] * fx
            row.append((top * (span - fy) + bottom * fy) // (span * span))
        result.append(row)
    return result


def protected_cells(size):
    """Full opposing deployment/build sectors and the objective plaza."""
    pad = max(8, size // 8)
    cells = {(x, y) for x in range(pad) for y in range(pad)}
    cells.update((size - 1 - x, size - 1 - y) for x, y in tuple(cells))
    middle = size // 2
    cells.update(_square((middle, middle), 4, size))
    return cells


def resource_clusters(size):
    """Six mirrored clusters: home, forward and contested; 460 * size/32 ore.

    The new large-map budget is explicit to ruleset 10. Existing small-map
    deposits and the old 460 total are never modified by this function.
    """
    multiplier = size // 32
    centres = (((3, 3), 110), ((size // 4, size // 4), 70),
               ((size // 2 - 3, size // 2), 50))
    result = {}
    for (x, y), amount in centres:
        total = amount * multiplier
        parts = (total // 3 + total % 3, total // 3, total // 3)
        offsets = ((0, 0), (-2, 0), (0, 2)) if amount == 50 else ((0, 0), (2, 0), (0, 2))
        for offset, ore in zip(offsets, parts):
            pos = x + offset[0], y + offset[1]
            mirror = size - 1 - pos[0], size - 1 - pos[1]
            result[pos] = ore
            result[mirror] = ore
    return result


def _connected_components(size, blocked):
    seen = set()
    anchors = []
    for y in range(size):
        for x in range(size):
            start = (x, y)
            if start in blocked or start in seen:
                continue
            anchors.append(start)
            seen.add(start)
            queue = deque((start,))
            while queue:
                for point in _neighbours(queue.popleft()):
                    if _inside(point, size) and point not in blocked and point not in seen:
                        seen.add(point)
                        queue.append(point)
    return anchors


def _base_tiles(profile, seed, size, moisture, relief):
    default = {'earthlike_valley': 'grass', 'desert_badlands': 'sand',
               'volcanic_caldera': 'basalt', 'ice_shelf': 'ice',
               'ocean_platform': 'water', 'lunar_crater': 'regolith'}[profile]
    tiles = [[MATERIAL[default] for _ in range(size)] for _ in range(size)]
    middle = size // 2
    river_span = max(8, size // 8)
    banks = [middle + int(_number(seed, 'river', i) % (size // 5 + 1)) - size // 10
             for i in range(size // river_span + 2)]
    for y in range(size):
        section, phase = divmod(y, river_span)
        river_x = (banks[section] * (river_span - phase) + banks[section + 1] * phase) // river_span
        for x in range(size):
            if profile == 'earthlike_valley':
                tiles[y][x] = MATERIAL['grass' if moisture[y][x] >= 310 else 'soil']
                if abs(x - river_x) <= max(1, size // 64):
                    tiles[y][x] = MATERIAL['water']
                elif abs(x - river_x) <= max(3, size // 32 + 1):
                    tiles[y][x] = MATERIAL['soil']
            elif profile == 'desert_badlands':
                if relief[y][x] > 720:
                    tiles[y][x] = MATERIAL['basalt']
                elif abs(x - river_x) < max(3, size // 24):
                    tiles[y][x] = MATERIAL['soil']
            elif profile == 'volcanic_caldera':
                if abs(x - river_x) <= max(1, size // 64):
                    tiles[y][x] = MATERIAL['lava']
                elif relief[y][x] < 230:
                    tiles[y][x] = MATERIAL['regolith']
            elif profile == 'ice_shelf':
                if relief[y][x] > 780:
                    tiles[y][x] = MATERIAL['basalt']
                elif abs(x - river_x) <= 1 and (y // 10) % 3 != 1:
                    tiles[y][x] = MATERIAL['water']
            elif profile == 'lunar_crater':
                # Three broad crater rims; the visual bowl does not secretly
                # alter movement, weapon range or line of sight.
                for cx, cy, radius in ((size // 3, 2 * size // 3, size // 10),
                                       (2 * size // 3, size // 3, size // 8),
                                       (size // 2, size // 2, size // 5)):
                    distance = (x - cx) ** 2 + (y - cy) ** 2
                    if (radius - 2) ** 2 <= distance <= (radius + 2) ** 2:
                        tiles[y][x] = MATERIAL['basalt']
    return tiles


def generate(body, kind, size=DEFAULT_SIZE, profile=None):
    """Return (blocked, exact public surface map, deposits) for a new match."""
    if (not isinstance(body, str) or not 0 < len(body) <= 128
            or not isinstance(kind, str) or kind not in COMPATIBLE
            or type(size) is not int or size not in SIZES):
        raise ValueError('unsupported surface map')
    choice_seed = sha256(f'battlefield-v{VERSION}:{body}:{kind}:{size}'.encode()).hexdigest()
    if profile is None:
        choices = COMPATIBLE[kind]
        profile = choices[_number(choice_seed, 'profile') % len(choices)]
    if not isinstance(profile, str) or profile not in COMPATIBLE[kind]:
        raise ValueError('surface profile does not match body kind')
    seed = sha256(f'battlefield-v{VERSION}:{body}:{kind}:{profile}:{size}'.encode()).hexdigest()
    moisture = _field(seed, 'moisture', size, max(8, size // 8))
    relief = _field(seed, 'relief', size, max(8, size // 10))
    tiles = _base_tiles(profile, seed, size, moisture, relief)
    middle = size // 2
    near, far = 6, size - 7
    landmarks = [
        {'id': 'gate-nw', 'kind': 'gateway', 'pos': [near, near]},
        {'id': 'gate-se', 'kind': 'gateway', 'pos': [far, far]},
        {'id': 'north-yard', 'kind': 'industrial_site', 'pos': [far, near]},
        {'id': 'south-yard', 'kind': 'industrial_site', 'pos': [near, far]},
        {'id': 'central-relay', 'kind': 'relay', 'pos': [middle, middle]},
        {'id': 'settlement-nw', 'kind': 'settlement', 'pos': [size // 4 + 5, size // 4 - 5]},
        {'id': 'settlement-se', 'kind': 'settlement', 'pos': [size - 1 - (size // 4 + 5), size - 1 - (size // 4 - 5)]},
    ]
    locations = {item['id']: tuple(item['pos']) for item in landmarks}
    link_specs = (('gate-nw', 'central-relay', 'arterial'),
                  ('central-relay', 'gate-se', 'arterial'),
                  ('gate-nw', 'north-yard', 'arterial'),
                  ('north-yard', 'gate-se', 'arterial'),
                  ('gate-nw', 'south-yard', 'arterial'),
                  ('south-yard', 'gate-se', 'arterial'),
                  ('gate-nw', 'settlement-nw', 'supply'),
                  ('settlement-nw', 'central-relay', 'utility'),
                  ('central-relay', 'settlement-se', 'utility'),
                  ('settlement-se', 'gate-se', 'supply'))
    links = []
    roads = set()
    road_material = MATERIAL['metal' if profile == 'ocean_platform' else 'concrete']
    for start, end, link_kind in link_specs:
        points = _path((locations[start], locations[end]))
        links.append({'from': start, 'to': end, 'kind': link_kind,
                      'points': [list(point) for point in points]})
        for point in points:
            roads.update(_square(point, 1 if link_kind != 'arterial' else 2, size))
    protected = protected_cells(size)
    deposits = resource_clusters(size)
    resources_clear = {p for pos in deposits for p in _square(pos, 2, size)}
    protected.update(resources_clear)
    for pos in protected:
        if tiles[pos[1]][pos[0]] in (MATERIAL['water'], MATERIAL['lava']):
            tiles[pos[1]][pos[0]] = road_material if profile == 'ocean_platform' else MATERIAL['soil']
    if profile == 'ocean_platform':
        for landmark in landmarks:
            for x, y in _square(tuple(landmark['pos']), max(4, size // 24), size):
                tiles[y][x] = MATERIAL['metal']
        # Each resource platform joins a guaranteed artery explicitly.
        for pos in deposits:
            target = min(roads, key=lambda p: (abs(p[0] - pos[0]) + abs(p[1] - pos[1]), p))
            for point in _line(pos, target):
                roads.update(_square(point, 1, size))
    if profile == 'earthlike_valley':
        # Settlement fields form readable rectangular plots beside roads.
        for marker in landmarks:
            if marker['kind'] != 'settlement':
                continue
            cx, cy = marker['pos']
            for x in range(cx - 7, cx - 1):
                for y in range(cy + 3, cy + 9):
                    if _inside((x, y), size) and tiles[y][x] != MATERIAL['water']:
                        tiles[y][x] = MATERIAL['soil' if y % 3 else 'grass']
    for x, y in roads:
        tiles[y][x] = road_material
    blocked = {(x, y) for y, row in enumerate(tiles) for x, tile in enumerate(row)
               if tile in (MATERIAL['water'], MATERIAL['lava'])}
    props = []
    used = set()
    reserved = protected | roads

    def add_prop(prop_kind, pos, blocking, scale=1.0, rotation=None):
        if (not _inside(pos, size) or pos in reserved or pos in used or pos in blocked
                or len(props) >= MAX_PROPS):
            return False
        props.append({'id': f'prop-{seed[:12]}-{len(props):04d}', 'kind': prop_kind,
                      'pos': list(pos), 'rotation': int(_number(seed, 'turn', *pos) % 4 if rotation is None else rotation),
                      'scale': float(scale), 'blocking': bool(blocking)})
        used.add(pos)
        if blocking:
            blocked.add(pos)
        return True

    # Readable civic/industrial ensembles around connected, open junctions.
    for landmark in landmarks:
        if landmark['kind'] == 'gateway':
            continue
        cx, cy = landmark['pos']
        civic = ('habitat', 'habitat', 'container', 'antenna', 'ruin', 'container')
        for index, (dx, dy) in enumerate(((-5, -3), (-5, 2), (4, -4), (5, 2), (-3, 5), (2, 5))):
            add_prop(civic[index], (cx + dx, cy + dy), True, 1.0, index % 4)
    for y in range(2, size - 2):
        for x in range(2, size - 2):
            point = x, y
            if point in reserved or point in blocked or point in used:
                continue
            roll = _number(seed, 'detail', x, y) % 1000
            scale = round(.65 + (_number(seed, 'scale', x, y) % 56) / 100, 2)
            if profile == 'earthlike_valley':
                if moisture[y][x] > 540 and relief[y][x] < 710 and roll < 205:
                    add_prop('tree_broadleaf' if moisture[y][x] > 620 else 'tree_conifer', point, True, scale)
                elif roll < 34:
                    add_prop('shrub', point, False, scale)
                elif relief[y][x] > 700 and roll < 100:
                    add_prop('boulder', point, True, scale)
            elif profile == 'desert_badlands':
                if relief[y][x] > 600 and roll < 105:
                    add_prop('boulder' if roll % 3 else 'basalt_spire', point, True, scale)
                elif roll < 8:
                    add_prop('shrub', point, False, .6)
            elif profile == 'volcanic_caldera':
                if relief[y][x] > 510 and roll < 145:
                    add_prop('basalt_spire', point, True, scale)
                elif roll < 22:
                    add_prop('boulder', point, False, scale)
            elif profile == 'ice_shelf':
                if relief[y][x] > 440 and roll < 155:
                    add_prop('ice_spire', point, True, scale)
                elif roll < 20:
                    add_prop('boulder', point, False, scale)
            elif profile == 'lunar_crater':
                if tiles[y][x] == MATERIAL['basalt'] and roll < 165:
                    add_prop('boulder', point, True, scale)
                elif roll < 24:
                    add_prop('boulder', point, False, scale)
            elif profile == 'ocean_platform' and roll < 45:
                add_prop('container' if roll % 3 else 'antenna', point, True, .8)

    # A single component pass, then batched carving to the central artery.
    # Never flood-fill after every decorative prop or obstacle candidate.
    anchors = _connected_components(size, blocked)
    if len(anchors) > 1:
        repaired = set()
        for anchor in anchors:
            if anchor == anchors[0]:
                continue
            for point in _line(anchor, (middle, middle)):
                repaired.update(_square(point, 1, size))
        blocked.difference_update(repaired)
        roads.update(repaired)
        props = [item for item in props if tuple(item['pos']) not in repaired]
        for x, y in repaired:
            tiles[y][x] = road_material
    surface = {'version': VERSION, 'body_id': body, 'body_kind': kind,
               'profile_id': profile, 'seed': seed, 'size': size, 'tiles': tiles,
               'palette': list(PALETTE), 'roads': [list(p) for p in sorted(roads)],
               'props': props, 'landmarks': landmarks, 'links': links}
    surface['digest'] = digest(surface)
    return frozenset(blocked), surface, deposits


def training_surface(op):
    """Add an exact neutral fallback to a hand-authored diagnostic Operation.

    Training fixtures may intentionally contain narrow or disconnected lanes.
    This adapter does not repair or alter their physics/deposits. Normal large
    maps are always created through generate/operation_for instead.
    """
    tiles = [[MATERIAL['soil'] for _ in range(op.size)] for _ in range(op.size)]
    for x, y in op.blocked:
        tiles[y][x] = MATERIAL['water']
    surface = {'version': VERSION, 'body_id': 'training', 'body_kind': 'rocky',
               'profile_id': 'training_ground', 'seed': 'training', 'size': op.size,
               'tiles': tiles, 'palette': list(PALETTE), 'roads': [], 'props': [],
               'landmarks': [], 'links': []}
    surface['digest'] = digest(surface)
    return surface


def validate_saved(op, data):
    """Validate static geometry and references without regenerating any map."""
    if not isinstance(data, dict) or set(data) != _FIELDS:
        raise ValueError('invalid saved surface map fields')
    size = data['size']
    training = (data['body_id'] == data['seed'] == 'training'
                and data['profile_id'] == 'training_ground' and data['body_kind'] == 'rocky')
    if (type(data['version']) is not int or data['version'] != VERSION
            or type(size) is not int or size != op.size or not 12 <= size <= 192
            or not training and size not in SIZES):
        raise ValueError('invalid saved surface map version or size')
    if not training and (not isinstance(data['body_id'], str) or not 0 < len(data['body_id']) <= 128
            or not isinstance(data['body_kind'], str) or data['body_kind'] not in COMPATIBLE
            or data['profile_id'] not in COMPATIBLE[data['body_kind']]
            or not isinstance(data['seed'], str) or len(data['seed']) != 64
            or any(c not in '0123456789abcdef' for c in data['seed'])):
        raise ValueError('invalid saved surface profile')
    if data['palette'] != list(PALETTE):
        raise ValueError('invalid saved material palette')
    tiles = data['tiles']
    if not isinstance(tiles, list) or len(tiles) != size:
        raise ValueError('invalid saved surface tiles')
    blocked = set()
    for y, row in enumerate(tiles):
        if not isinstance(row, list) or len(row) != size:
            raise ValueError('invalid saved surface tiles')
        for x, value in enumerate(row):
            if type(value) is not int or not 0 <= value < len(PALETTE):
                raise ValueError('invalid saved material index')
            if value in (MATERIAL['water'], MATERIAL['lava']):
                blocked.add((x, y))
    if not isinstance(data['roads'], list) or len(data['roads']) > size * size:
        raise ValueError('invalid saved roads')
    roads = {_point(point, size) for point in data['roads']}
    if len(roads) != len(data['roads']) or any(tiles[y][x] not in (MATERIAL['concrete'], MATERIAL['metal']) for x, y in roads):
        raise ValueError('invalid saved road geometry')
    props = data['props']
    if not isinstance(props, list) or len(props) > MAX_PROPS:
        raise ValueError('invalid saved map props')
    identities, positions = set(), set()
    for prop in props:
        if (not isinstance(prop, dict) or set(prop) != {'id', 'kind', 'pos', 'rotation', 'scale', 'blocking'}
                or not isinstance(prop['id'], str) or not 0 < len(prop['id']) <= 128
                or prop['id'] in identities or not isinstance(prop['kind'], str)
                or prop['kind'] not in PROP_KINDS or type(prop['rotation']) is not int
                or not 0 <= prop['rotation'] <= 3 or type(prop['scale']) not in (int, float)
                or not math.isfinite(prop['scale']) or not .4 <= prop['scale'] <= 1.4
                or type(prop['blocking']) is not bool):
            raise ValueError('invalid saved map prop')
        point = _point(prop['pos'], size)
        if point in positions or point in roads or point in blocked:
            raise ValueError('invalid saved prop position')
        identities.add(prop['id'])
        positions.add(point)
        if prop['blocking']:
            blocked.add(point)
    if blocked != set(op.blocked) or roads.intersection(blocked):
        raise ValueError('saved surface collision mask differs from simulation')
    if not isinstance(data['landmarks'], list) or len(data['landmarks']) > 64:
        raise ValueError('invalid saved landmarks')
    landmarks = {}
    for marker in data['landmarks']:
        if (not isinstance(marker, dict) or set(marker) != {'id', 'kind', 'pos'}
                or not isinstance(marker['id'], str) or not 0 < len(marker['id']) <= 128
                or marker['id'] in landmarks or not isinstance(marker['kind'], str)
                or marker['kind'] not in LANDMARK_KINDS):
            raise ValueError('invalid saved landmark')
        point = _point(marker['pos'], size)
        if point in blocked:
            raise ValueError('landmark lies in blocked terrain')
        landmarks[marker['id']] = point
    if not isinstance(data['links'], list) or len(data['links']) > 128:
        raise ValueError('invalid saved infrastructure links')
    links = set()
    for link in data['links']:
        if (not isinstance(link, dict) or set(link) != {'from', 'to', 'kind', 'points'}
                or not isinstance(link['from'], str) or not isinstance(link['to'], str)
                or link['from'] not in landmarks or link['to'] not in landmarks
                or link['from'] == link['to'] or not isinstance(link['kind'], str)
                or link['kind'] not in LINK_KINDS
                or not isinstance(link['points'], list) or not 2 <= len(link['points']) <= size * 6):
            raise ValueError('invalid saved infrastructure link')
        identity = link['from'], link['to'], link['kind']
        if identity in links:
            raise ValueError('duplicate saved infrastructure link')
        links.add(identity)
        points = [_point(point, size) for point in link['points']]
        if (points[0] != landmarks[link['from']] or points[-1] != landmarks[link['to']]
                or any(point not in roads for point in points)
                or any(abs(a[0] - b[0]) + abs(a[1] - b[1]) != 1 for a, b in zip(points, points[1:]))):
            raise ValueError('invalid saved link route')
    if not training:
        if (blocked.intersection(protected_cells(size)) or blocked.intersection(op.deposits)
                or not roads or len(landmarks) < 5 or len(links) < 6
                or len(_connected_components(size, blocked)) != 1):
            raise ValueError('saved map violates deployment or connected-route contract')
    try:
        fingerprint = digest(data)
    except (TypeError, ValueError) as exc:
        raise ValueError('invalid saved map digest input') from exc
    if not isinstance(data['digest'], str) or data['digest'] != fingerprint:
        raise ValueError('saved map digest mismatch')
    return deepcopy(data)
