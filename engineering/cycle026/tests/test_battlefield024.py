"""Large planetary map generation, authoritative geometry and saved contracts."""
from collections import Counter, deque
from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pulsarark_lab import planetary_battlefield as maps
from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.planetary_terrain import operation_for


PAIRS = (('rocky', 'earthlike_valley'), ('rocky', 'desert_badlands'),
         ('volcanic', 'volcanic_caldera'), ('ice', 'ice_shelf'),
         ('ocean', 'ocean_platform'), ('moon', 'lunar_crater'))


def generated(kind='rocky', profile='earthlike_valley', size=64, body='test-battlefield024'):
    blocked, data, deposits = maps.generate(body, kind, size, profile)
    return SimpleNamespace(size=size, blocked=blocked, deposits=deposits), data


def reachable(size, blocked, start):
    seen = {start}
    queue = deque((start,))
    while queue:
        x, y = queue.popleft()
        for pos in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= pos[0] < size and 0 <= pos[1] < size and pos not in blocked and pos not in seen:
                seen.add(pos)
                queue.append(pos)
    return seen


class Battlefield024Tests(unittest.TestCase):
    def test_six_profiles_have_distinct_surfaces_and_authored_infrastructure(self):
        identities = set()
        for kind, profile in PAIRS:
            with self.subTest(profile=profile):
                op, data = generated(kind, profile)
                maps.validate_saved(op, data)
                identities.add(data['digest'])
                self.assertEqual(data['profile_id'], profile)
                self.assertGreaterEqual(len(data['landmarks']), 7)
                self.assertGreaterEqual(len(data['links']), 10)
                self.assertTrue(any(p['kind'] in ('habitat', 'antenna', 'container', 'ruin') for p in data['props']))
                kinds = Counter(p['kind'] for p in data['props'])
                if profile == 'earthlike_valley':
                    self.assertGreater(kinds['tree_broadleaf'] + kinds['tree_conifer'], 20)
                    self.assertGreater(kinds['shrub'], 0)
                    self.assertIn(maps.MATERIAL['water'], {cell for row in data['tiles'] for cell in row})
                elif profile == 'ice_shelf':
                    self.assertGreater(kinds['ice_spire'], 0)
                elif profile == 'volcanic_caldera':
                    self.assertGreater(kinds['basalt_spire'], 0)
                elif profile == 'ocean_platform':
                    self.assertGreater(len(op.blocked), op.size * op.size // 3)
                    self.assertTrue(all(data['tiles'][y][x] == maps.MATERIAL['metal'] for x, y in data['roads']))
        self.assertEqual(len(identities), 6)

    def test_generation_is_deterministic_and_identity_depends_on_body_profile_size(self):
        first = maps.generate('stable-body', 'rocky', 64, 'earthlike_valley')
        second = maps.generate('stable-body', 'rocky', 64, 'earthlike_valley')
        self.assertEqual(first, second)
        variants = [maps.generate('other-body', 'rocky', 64, 'earthlike_valley'),
                    maps.generate('stable-body', 'rocky', 64, 'desert_badlands'),
                    maps.generate('stable-body', 'rocky', 96, 'earthlike_valley')]
        self.assertEqual(len({first[1]['digest'], *(v[1]['digest'] for v in variants)}), 4)

    def test_default_surface_is_large_and_compatible_with_physical_kind(self):
        op = operation_for('large-default-024', 'rocky', ruleset=10)
        self.assertEqual(op.size, 128)
        self.assertIn(op.surface['profile_id'], maps.COMPATIBLE['rocky'])
        self.assertEqual(op.surface['body_kind'], 'rocky')
        self.assertEqual(op.biome, op.surface['profile_id'])
        self.assertEqual(sum(op.deposits.values()), 1840)
        self.assertEqual(operation_for('ice-default-024', 'ice', ruleset=10).surface['profile_id'], 'ice_shelf')

    def test_requested_profile_never_reclassifies_body_or_allows_gas_ground(self):
        for kind, profile in (('gas', None), ('gas', 'earthlike_valley'),
                              ('ice', 'earthlike_valley'), ('rocky', 'ocean_platform'),
                              ('rocky', 'unknown'), ('ocean', 'lunar_crater')):
            with self.subTest(kind=kind, profile=profile):
                with self.assertRaises(ValueError):maps.generate('body', kind, 64, profile)
        for size in (24, 65, 256, True, 128.0):
            with self.subTest(size=size):
                with self.assertRaises(ValueError):maps.generate('body', 'rocky', size)

    def test_all_large_sizes_keep_mirrored_resource_clusters_and_full_start_areas(self):
        for size in maps.SIZES:
            with self.subTest(size=size):
                op, data = generated(size=size)
                self.assertEqual(sum(op.deposits.values()), 460 * (size // 32))
                self.assertEqual(len(op.deposits), 18)
                objective = {(x, y) for x in (size // 2 - 1, size // 2)
                             for y in (size // 2 - 1, size // 2)}
                self.assertFalse(objective.intersection(op.deposits))
                for (x, y), amount in op.deposits.items():
                    self.assertEqual(op.deposits[size - 1 - x, size - 1 - y], amount)
                    self.assertNotIn((x, y), op.blocked)
                pad = max(8, size // 8)
                protected = {(x, y) for x in range(pad) for y in range(pad)}
                protected |= {(size - 1 - x, size - 1 - y) for x, y in tuple(protected)}
                self.assertFalse(protected.intersection(op.blocked))
                self.assertLessEqual(len(data['props']), 4096)

    def test_static_playable_area_is_connected_with_headquarters_footprints(self):
        for kind, profile in PAIRS:
            with self.subTest(profile=profile):
                op, data = generated(kind, profile)
                headquarters = {(x, y) for x in (1, 2) for y in (1, 2)}
                headquarters |= {(op.size - 1 - x, op.size - 1 - y) for x, y in tuple(headquarters)}
                occupied = set(op.blocked) | headquarters
                seen = reachable(op.size, occupied, (6, 6))
                self.assertEqual(len(seen), op.size * op.size - len(occupied))
                self.assertIn((op.size - 7, op.size - 7), seen)
                self.assertIn((op.size // 2, op.size // 2), seen)
                for x, y in op.deposits:
                    self.assertTrue(any(p in seen for p in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))))

    def test_three_route_bands_are_wide_and_landmark_links_follow_actual_roads(self):
        op, data = generated()
        roads = {tuple(p) for p in data['roads']}
        self.assertIn((6, 6), roads)
        self.assertIn((57, 6), roads)
        self.assertIn((6, 57), roads)
        self.assertIn((32, 32), roads)
        self.assertIn((57, 57), roads)
        landmarks = {m['id']: m['pos'] for m in data['landmarks']}
        for link in data['links']:
            self.assertEqual(link['points'][0], landmarks[link['from']])
            self.assertEqual(link['points'][-1], landmarks[link['to']])
            for x, y in link['points']:
                self.assertTrue({(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}.issubset(roads))
        self.assertFalse(roads.intersection(op.blocked))
        self.assertFalse(roads.intersection(tuple(p['pos']) for p in data['props']))

    def test_visible_blockers_exactly_match_server_collision_mask(self):
        for kind, profile in PAIRS:
            with self.subTest(profile=profile):
                op, data = generated(kind, profile)
                blocking = {(x, y) for y, row in enumerate(data['tiles']) for x, tile in enumerate(row)
                            if data['palette'][tile] in ('water', 'lava')}
                blocking |= {tuple(p['pos']) for p in data['props'] if p['blocking']}
                self.assertEqual(blocking, set(op.blocked))

    def test_saved_map_roundtrip_uses_snapshot_without_generation(self):
        op = operation_for('persisted-earth', 'rocky', ruleset=10, size=64, profile='earthlike_valley')
        checkpoint = encode(op)
        with patch.object(maps, 'generate', side_effect=AssertionError('checkpoint regeneration')):
            restored = decode(checkpoint)
        self.assertEqual(checkpoint, encode(restored))
        self.assertEqual(op.surface, restored.surface)
        self.assertIsNot(op.surface, restored.surface)
        before = deepcopy(restored.surface)
        public = restored.view('human')['surface']
        public['tiles'][0][0] = 999
        self.assertEqual(restored.surface, before)
        self.assertEqual(restored.view('human')['surface'], restored.view('android')['surface'])

    def test_training_fallback_preserves_authored_narrow_or_disconnected_physics(self):
        blocked = {(8, y) for y in range(24)}
        op = Operation(24, blocked, ruleset=10)
        data = maps.training_surface(op)
        restored = maps.validate_saved(op, data)
        self.assertEqual(restored, data)
        self.assertEqual(op.blocked, frozenset(blocked))
        self.assertEqual(data['profile_id'], 'training_ground')
        self.assertEqual(data['roads'], [])

    def test_malformed_map_is_rejected_even_with_a_recomputed_digest(self):
        op, original = generated()
        def reject(change):
            data = deepcopy(original)
            change(data)
            data['digest'] = maps.digest(data)
            with self.assertRaises(ValueError):maps.validate_saved(op, data)
        changes = [
            lambda d: d.update(version=True),
            lambda d: d.update(size=65),
            lambda d: d.update(profile_id='ocean_platform'),
            lambda d: d['tiles'][0].__setitem__(0, True),
            lambda d: d['tiles'].pop(),
            lambda d: d['roads'].append(d['roads'][0]),
            lambda d: d['props'][0].update(kind='enemy_tank'),
            lambda d: d['props'][0].update(rotation=True),
            lambda d: d['props'][0].update(scale=-1),
            lambda d: d['props'][0].update(pos=d['roads'][0]),
            lambda d: d['props'][0].update(side='android'),
            lambda d: d['landmarks'][0].update(kind=[]),
            lambda d: d['links'][0].update(to='missing-landmark'),
            lambda d: d['links'][0].update(points=[d['links'][0]['points'][0],d['links'][0]['points'][-1]]),
            lambda d: d['links'][0].update(kind=[]),
        ]
        for index, change in enumerate(changes):
            with self.subTest(case=index):reject(change)
        modified = deepcopy(original)
        modified['props'][0]['scale'] = .55
        with self.assertRaisesRegex(ValueError, 'digest'):maps.validate_saved(op, modified)
        wrong_mask = SimpleNamespace(size=op.size, blocked=set(op.blocked) | {(0, 0)}, deposits=op.deposits)
        with self.assertRaisesRegex(ValueError, 'collision'):maps.validate_saved(wrong_mask, original)

    def test_legacy_surface_snapshots_are_byte_identical_to_published_cycle023(self):
        expected = {
            (1,'rocky'):'382cde3a5ddbd19a132e1b53f10af3e5f6933aa964b78bfe943101b894d1304e',
            (1,'ice'):'a2572cbee4a37417c57cf8ab4ad4b0596474488ca28e20937c853a7d41b44d79',
            (6,'rocky'):'1f42e34f420dedf5081da903c026b872b933621ba1d409f817b4d8420f484d18',
            (6,'ice'):'858bbbc42c6838d5f4d1a85be7cf5984471321979ad779a074e174445b0e6c4c',
            (8,'rocky'):'660766e8536fcf18c35697f2433a0e1fc05d7f314be0d70f24d66905bdc1f5a1',
            (8,'ice'):'030d04ab4106fd6721fc01912cf2a09b4b1260eb123244f0123bda8276a5b85e',
            (9,'rocky'):'2c7d933d15df24fd8655c21809d878aedacefd311ca6b509b528fda777cd9823',
            (9,'ice'):'fac9d0e661d13b0532d39ab1ab3660b8cf64ffa777d81983567a4ee63dde3ee4',
        }
        for (version, kind), fingerprint in expected.items():
            with self.subTest(version=version, kind=kind):
                op = operation_for('terrain-024-legacy', kind, ruleset=version)
                self.assertEqual(sha256(encode(op).encode()).hexdigest(), fingerprint)
                self.assertNotIn('surface', op.view('human'))
                with self.assertRaises(ValueError):operation_for('body', kind, ruleset=version, size=128)


if __name__ == '__main__':
    unittest.main()
