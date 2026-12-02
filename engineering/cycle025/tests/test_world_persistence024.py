"""Persist large surface maps and explicit factions without regeneration.

Checkpoint corruption is a trusted-storage test, not a client submission path.
Persistent tests create disposable local campaign databases through the normal
preview adapter; construction, scheduler steps and retries use its real APIs.
"""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from pulsarark_lab import planetary_battlefield as maps, planetary_factions
from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.economy import Economy
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.planetary_terrain import operation_for
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER


class WorldCheckpoint024Tests(unittest.TestCase):
    def test_every_faction_preserves_stats_and_surface_through_a_live_tick_and_roundtrip(self):
        for faction in planetary_factions.FACTION_IDS:
            with self.subTest(faction=faction):
                assignment = {'human': faction, 'android': 'concord'}
                op = operation_for('faction-checkpoint-' + faction, 'rocky', ruleset=10,
                                   profile='earthlike_valley', size=64, factions=assignment)
                generator = op.build('human', 'generator', (0, 1))
                op.step()
                saved = encode(op)
                with patch.object(maps, 'generate', side_effect=AssertionError('regenerated saved map')):
                    restored = decode(saved)
                self.assertEqual(encode(restored), saved)
                self.assertEqual(restored.factions, assignment)
                self.assertEqual(restored.surface, op.surface)
                self.assertEqual(restored.entities[generator].hp, op.entities[generator].hp)
                self.assertEqual(restored.view('human')['faction']['id'], faction)
                for _ in range(3):
                    op.step();restored.step()
                self.assertEqual(encode(restored), encode(op))
                self.assertEqual(restored.view('human'), op.view('human'))
                self.assertEqual(restored.view('android'), op.view('android'))

    def test_missing_or_invalid_world_faction_versions_are_rejected(self):
        saved = json.loads(encode(operation_for('strict-world-version', 'rocky', ruleset=10, size=64)))
        for field in ('surface', 'factions', 'faction_version'):
            data = deepcopy(saved);data.pop(field)
            with self.subTest(missing=field), self.assertRaises(ValueError):decode(json.dumps(data))
        changes = ({'faction_version': True}, {'faction_version': 2},
                   {'factions': None}, {'factions': []},
                   {'factions': {'human': 'ark'}},
                   {'factions': {'human': 'ark', 'android': 'not-a-faction'}},
                   {'factions': {'human': 'ark', 'android': 'meridian', 'observer': 'concord'}},
                   {'version': 10, 'ruleset': 9}, {'version': 11, 'ruleset': 11})
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                decode(json.dumps({**saved, **change}))

    def test_saved_map_hash_dimensions_profile_and_collision_corruption_are_rejected(self):
        saved = json.loads(encode(operation_for('strict-world-map', 'rocky', ruleset=10,
                                               size=64, profile='earthlike_valley')))
        changes = (
            lambda d: d['surface'].update(digest='0' * 64),
            lambda d: d['surface'].update(size=96),
            lambda d: d['surface'].update(version=2),
            lambda d: d['surface']['tiles'][0].pop(),
            lambda d: d['surface'].update(body_kind='gas'),
            lambda d: d.update(biome='ice_shelf'),
            lambda d: d['blocked'].append([0, 0]),
        )
        for index, change in enumerate(changes):
            data = deepcopy(saved);change(data)
            if index != 0:
                data['surface']['digest'] = maps.digest(data['surface'])
            with self.subTest(case=index), self.assertRaises(ValueError):decode(json.dumps(data))

    def test_ruleset9_rejects_appended_world_fields_and_keeps_its_original_shape(self):
        op = Operation(ruleset=9)
        saved = encode(op)
        data = json.loads(saved)
        self.assertEqual(encode(decode(saved)), saved)
        for field, value in (('surface', {}), ('factions', {'human': 'ark', 'android': 'concord'}),
                             ('faction_version', 1)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'legacy'):
                decode(json.dumps({**data, field: value}))
        self.assertNotIn('surface', op.view('human'))
        self.assertNotIn('faction', op.view('human'))


class PersistentWorld024Tests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'world024.db'
        self.session = FrontierDemoSession(self.path, ruleset=10, profile='earthlike_valley',
                                           size=64, faction='concord', enemy_faction='frontier')

    def checkpoint(self):
        with self.session.e.transaction() as db:
            return db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',
                              (self.session.battle,)).fetchone()[0]

    def test_reopen_and_default_service_preserve_large_map_factions_and_accepted_build(self):
        start = self.session.state()
        request = {'action': 'build', 'kind': 'generator', 'pos': [0, 1],
                   'request_id': 'world024-paid-generator', 'revision': start['revision']}
        built = self.session.action(request)
        self.assertEqual(built['credits'], start['credits'] - 35)
        self.session.step()
        before = self.session.state();checkpoint = self.checkpoint()
        with patch.object(maps, 'generate', side_effect=AssertionError('regenerated on reopen')):
            restored = FrontierDemoSession(self.path, resume=True)
            self.assertEqual(restored.state(), before)
            self.assertEqual(Frontier(Economy(self.path)).battle_view(GALAXY, PLAYER, restored.battle), before)
        self.assertEqual(self.checkpoint(), checkpoint)
        op = decode(checkpoint)
        self.assertEqual(op.factions, {'human': 'concord', 'android': 'frontier'})
        self.assertEqual(op.surface['profile_id'], 'earthlike_valley')
        self.assertEqual(op.size, 64)
        self.assertEqual(restored.action(request), before)
        self.assertEqual(self.checkpoint(), checkpoint)
        with self.session.e.transaction() as db:
            count = db.execute('SELECT count(*) FROM frontier_commands WHERE battle=? AND request=?',
                               (restored.battle, request['request_id'])).fetchone()[0]
        self.assertEqual(count, 1)

    def test_resume_accepts_identical_options_but_rejects_every_changed_saved_option_before_writes(self):
        before = self.session.state();checkpoint = self.checkpoint()
        identical = FrontierDemoSession(self.path, resume=True, ruleset=10,
                                        profile='earthlike_valley', size=64,
                                        faction='concord', enemy_faction='frontier')
        self.assertEqual(identical.state(), before)
        for change in ({'ruleset': 9}, {'profile': 'desert_badlands'}, {'size': 96},
                       {'faction': 'ark'}, {'enemy_faction': 'meridian'}):
            raw_before = self.path.read_bytes()
            with self.subTest(change=change), self.assertRaises(ValueError):
                FrontierDemoSession(self.path, resume=True, **change)
            self.assertEqual(self.path.read_bytes(), raw_before)
            self.assertEqual(self.checkpoint(), checkpoint)

    def test_reads_and_projection_mutation_do_not_rewrite_world_snapshot(self):
        before = self.checkpoint()
        value = self.session.state()
        value['surface']['tiles'][0][0] = 999
        value['surface']['props'].clear()
        value['faction']['name'] = 'changed by reader'
        for _ in range(3):
            state = self.session.state()
            self.assertNotEqual(state['surface']['tiles'][0][0], 999)
            self.assertTrue(state['surface']['props'])
            self.assertNotEqual(state['faction']['name'], 'changed by reader')
            self.assertEqual(self.checkpoint(), before)

    def test_large_saved_map_accepts_single_group_and_rally_orders_beyond_63(self):
        self.path = self.path.with_name('world024-large.db')
        self.session = FrontierDemoSession(self.path, ruleset=10, size=128,
                                           profile='earthlike_valley')
        # Trusted placement isolates the command boundary; paid production is
        # covered above. No client may submit this fixture or a checkpoint.
        op = decode(self.checkpoint())
        units = [op._add('human', 'scout', pos) for pos in ((6, 3), (6, 4))]
        factory = op._add('human', 'factory', (3, 0))
        for uid in (*units, factory):op.entities[uid].ready = 0
        with self.session.e.transaction() as db:
            db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',
                       (encode(op), self.session.battle))
        # An ordinary service instance must use saved bounds, not its v1
        # default for creating future battles.
        self.session.f = Frontier(Economy(self.path))
        initial_credits = self.session.state()['credits']
        requests = []
        for action in ('command', 'group'):
            for kind in ('move', 'attack_move', 'investigate'):
                target = [64, 64] if action == 'command' else [65, 64]
                subjects = {'unit': units[0]} if action == 'command' else {'units': units}
                requests.append({'action': action, 'kind': kind, 'target': target, **subjects})
        requests.append({'action': 'command', 'unit': factory, 'kind': 'rally', 'target': [64, 64]})
        for index, data in enumerate(requests):
            with self.subTest(action=data['action'], kind=data['kind']):
                request = {**data, 'request_id': f'large-order-{index}',
                           'revision': self.session.state()['revision']}
                result = self.session.action(request)
                checkpoint = self.checkpoint()
                saved = decode(checkpoint)
                if data['kind'] == 'rally':
                    self.assertEqual(saved.rally_points[factory], (64, 64))
                else:
                    members = units if data['action'] == 'group' else units[:1]
                    for uid in members:
                        kind, target = saved.entities[uid].order
                        self.assertEqual(kind, data['kind'])
                        self.assertTrue(max(target) >= 64)
                        self.assertLessEqual(saved._distance(target, tuple(data['target'])), 1)
                self.assertEqual(self.session.action(request), result)
                self.assertEqual(self.checkpoint(), checkpoint)
        for index, data in enumerate(requests):
            with self.subTest(rejected=data['kind'], action=data['action']):
                before = self.session.state();checkpoint = self.checkpoint()
                request = {**data, 'target': [128, 64], 'request_id': f'outside-order-{index}',
                           'revision': before['revision']}
                raw_before = self.path.read_bytes()
                with self.assertRaisesRegex(ValueError, 'coordinate'):
                    self.session.action(request)
                self.assertEqual(self.session.state(), before)
                self.assertEqual(self.checkpoint(), checkpoint)
                self.assertEqual(self.path.read_bytes(), raw_before)
        with self.session.e.transaction() as db:
            accepted = db.execute('SELECT count(*) FROM frontier_commands WHERE battle=?',
                                  (self.session.battle,)).fetchone()[0]
        self.assertEqual(accepted, len(requests))
        self.assertEqual(self.session.state()['credits'], initial_credits)
        self.assertEqual(FrontierDemoSession(self.path, resume=True).state(), self.session.state())

    def test_corrupt_saved_faction_or_map_is_rejected_on_reopen_without_repair(self):
        original = json.loads(self.checkpoint())
        for change in ('map_digest', 'null_factions', 'faction_version'):
            corrupted = deepcopy(original)
            if change == 'map_digest':corrupted['surface']['digest'] = 'f' * 64
            elif change == 'null_factions':corrupted['factions'] = None
            else:corrupted['faction_version'] = True
            with self.session.e.transaction() as db:
                db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',
                           (json.dumps(corrupted), self.session.battle))
            raw_before = self.path.read_bytes()
            with self.subTest(change=change), self.assertRaises(ValueError):
                FrontierDemoSession(self.path, resume=True)
            self.assertEqual(self.path.read_bytes(), raw_before)
            with sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True) as db:
                current = json.loads(db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',
                                               (self.session.battle,)).fetchone()[0])
            self.assertEqual(current, corrupted)


if __name__ == '__main__':
    unittest.main()
