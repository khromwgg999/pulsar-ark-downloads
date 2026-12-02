"""Observer memory and real investigate orders; fixtures are trusted test setup.

Preplaced units isolate fog/combat cases. These are not paid campaign matches;
the persistent HTTP, receipts and shared budget have separate integration tests.
"""
import copy
import json
import unittest

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import Operation, UNITS
from pulsarark_lab import tactical_groups


def spawn(op, side, kind, pos):
    uid = op._add(side, kind, pos)
    op.entities[uid].ready = op.tick
    return uid


def stale_fixture():
    """A sampled contact followed by a trusted relocation of the observer."""
    op = Operation(ruleset=8)
    observer = spawn(op, 'human', 'scout', (5, 8))
    enemy = spawn(op, 'android', 'scout', (10, 8))
    op.step()
    op.entities[observer].pos = (2, 8)
    op.step()
    return op, observer, enemy


class ReconObservation022Tests(unittest.TestCase):
    def test_polling_never_records_or_mutates_observations(self):
        op = Operation(ruleset=8)
        spawn(op, 'human', 'scout', (5, 8))
        enemy = spawn(op, 'android', 'scout', (10, 8))
        before = encode(op)
        for _ in range(5):
            self.assertIn(enemy, {e['id'] for e in op.view('human')['entities']})
            self.assertEqual(op.view('human')['contacts'], [])
            op.view('android')
        self.assertEqual(encode(op), before)
        self.assertEqual(op.recon_contacts['human'], {})
        op.step()
        self.assertIn(enemy, op.recon_contacts['human'])
        self.assertEqual(op.view('human')['contacts'], [])

    def test_ordinary_retreat_leaves_only_last_observed_geometry(self):
        op = Operation(ruleset=8)
        observer = spawn(op, 'human', 'scout', (5, 8))
        enemy = spawn(op, 'android', 'scout', (10, 8))
        op.step()
        op.command('human', observer, 'move', (2, 8))
        for _ in range(3):
            op.step()
        self.assertNotIn(enemy, op.visible('human'))
        contact, = op.view('human')['contacts']
        self.assertEqual(contact['id'], enemy)
        self.assertEqual(contact['pos'], (10, 8))
        self.assertEqual(contact['footprint'], (1, 1))
        self.assertEqual(contact['last_seen_tick'], 2)
        self.assertEqual(contact['age_ticks'], 2)
        self.assertEqual(set(contact), {'id', 'side', 'kind', 'pos', 'footprint',
                                        'last_seen_tick', 'age_ticks'})
        self.assertNotIn('android-2', json.dumps(op.view('human')))

    def test_hidden_move_damage_orders_and_death_do_not_change_public_memory(self):
        original, observer, enemy = stale_fixture()
        worlds = [decode(encode(original)) for _ in range(3)]
        worlds[1].entities[enemy].pos = (18, 6)
        worlds[1].entities[enemy].hp = 1
        worlds[1].command('android', enemy, 'move', (20, 6))
        del worlds[2].entities[enemy]
        for _ in range(4):
            for op in worlds:
                self.assertNotIn(enemy, op.visible('human'))
                op.step()
            expected = worlds[0].view('human')
            for op in worlds[1:]:
                self.assertEqual(op.view('human'), expected)
                self.assertEqual(op.recon_contacts['human'], worlds[0].recon_contacts['human'])
            self.assertEqual(expected['contacts'][0]['pos'], (10, 8))

    def test_stale_projection_is_independent_and_side_scoped(self):
        op, observer, enemy = stale_fixture()
        before = encode(op)
        projected = op.view('human')
        projected['contacts'][0]['kind'] = 'corrupted'
        projected['contacts'][0]['pos'] = (0, 0)
        projected['contacts'].clear()
        self.assertEqual(encode(op), before)
        self.assertEqual(op.view('human')['contacts'][0]['kind'], 'scout')
        self.assertNotIn(enemy, {c['id'] for c in op.view('android')['contacts']})
        for invalid in ('spectator', None):
            with self.subTest(side=invalid), self.assertRaises(ValueError):
                op.view(invalid)

    def test_reacquisition_replaces_history_and_does_not_duplicate_live_target(self):
        op, observer, enemy = stale_fixture()
        op.entities[enemy].pos = (7, 8)
        op.step()
        self.assertEqual(op.view('human')['contacts'], [])
        self.assertEqual(next(e for e in op.view('human')['entities'] if e['id'] == enemy)['pos'], (7, 8))
        seen = op.tick
        op.entities[observer].pos = (2, 0)
        op.step()
        contact, = op.view('human')['contacts']
        self.assertEqual((contact['pos'], contact['last_seen_tick']), ((7, 8), seen))

    def test_last_seen_120_is_retained_and_121_is_forgotten(self):
        op, observer, enemy = stale_fixture()
        last_seen = op.view('human')['contacts'][0]['last_seen_tick']
        while op.tick - last_seen < 120:
            op.step()
        self.assertEqual(op.view('human')['contacts'][0]['age_ticks'], 120)
        self.assertEqual(encode(decode(encode(op))), encode(op))
        op.step()
        self.assertEqual(op.view('human')['contacts'], [])
        self.assertNotIn(enemy, op.recon_contacts['human'])

    def test_empty_partial_building_footprint_does_not_prove_absence(self):
        op = Operation(ruleset=8)
        observer = spawn(op, 'human', 'scout', (6, 5))
        factory = spawn(op, 'android', 'factory', (12, 5))
        op.step()  # Only the near edge is in this scout's six-cell sight.
        self.assertIn(factory, op.recon_contacts['human'])
        op.entities[observer].pos = (0, 5)
        op.step()
        del op.entities[factory]  # Unobserved loss, not a combat notification.
        op.command('human', observer, 'move', (9, 5))
        for _ in range(6):
            op.step()
        self.assertEqual(op.entities[observer].pos, (6, 5))
        self.assertEqual(op.view('human')['contacts'][0]['footprint'], (3, 2))
        for _ in range(3):
            op.step()
        self.assertEqual(op.entities[observer].pos, (9, 5))
        self.assertEqual(op.view('human')['contacts'], [])
        self.assertNotIn(factory, op.recon_contacts['human'])

    def test_witnessed_mutual_death_leaves_no_phantom_after_observer_dies(self):
        op = Operation(ruleset=8)
        human = spawn(op, 'human', 'warden', (8, 6))
        android = spawn(op, 'android', 'scout', (10, 6))
        op.step()
        self.assertIn(android, op.recon_contacts['human'])
        self.assertIn(human, op.recon_contacts['android'])
        for side, uid in (('human', human), ('android', android)):
            op.entities[uid].hp = 1
            op.command(side, uid, 'hold', None)
        op.step()
        self.assertNotIn(human, op.entities)
        self.assertNotIn(android, op.entities)
        self.assertNotIn(android, op.recon_contacts['human'])
        self.assertNotIn(human, op.recon_contacts['android'])
        self.assertEqual(op.view('human')['contacts'], [])

    def test_long_match_retains_at_most_256_historical_contacts(self):
        op = Operation(size=64, ruleset=8)
        op.tick = 110
        # Valid prior observations of retired identities, not 256 live spawns.
        for index in range(256):
            uid = 'retired-' + str(index)
            op.recon_contacts['human'][uid] = {
                'id': uid, 'side': 'android', 'kind': 'scout', 'pos': (40, 10),
                'footprint': (1, 1), 'last_seen_tick': 99 if index == 0 else 100,
            }
        self.assertEqual(encode(decode(encode(op))), encode(op))
        spawn(op, 'human', 'scout', (5, 5))
        latest = spawn(op, 'android', 'scout', (10, 5))
        op.step()
        self.assertEqual(len(op.recon_contacts['human']), 256)
        self.assertIn(latest, op.recon_contacts['human'])
        self.assertNotIn('retired-0', op.recon_contacts['human'])


class ReconCheckpoint022Tests(unittest.TestCase):
    def test_roundtrip_keeps_history_of_unseen_dead_entity_and_future_commands(self):
        op, observer, enemy = stale_fixture()
        del op.entities[enemy]
        original = encode(op)
        resumed = decode(original)
        self.assertEqual(encode(resumed), original)
        self.assertEqual(resumed.view('human'), op.view('human'))
        resumed.recon_contacts['human'][enemy]['pos'] = (20, 5)
        self.assertEqual(encode(op), original)
        resumed = decode(original)
        for current in (op, resumed):
            current.command('human', observer, 'investigate', (10, 8))
        for _ in range(10):
            op.step()
            resumed.step()
            self.assertEqual(encode(resumed), encode(op))
            self.assertEqual(resumed.view('human'), op.view('human'))
        self.assertEqual(op.entities[observer].order, ('hold', (10, 8)))

    def test_malformed_observer_collections_are_rejected(self):
        op, observer, enemy = stale_fixture()
        good = json.loads(encode(op))
        for invalid in (None, [], {}, {'human': {}}, {'human': {}, 'android': {}, 'other': {}},
                        {'human': [], 'android': {}}):
            bad = copy.deepcopy(good)
            bad['recon_contacts'] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                decode(json.dumps(bad))
        bad = copy.deepcopy(good)
        del bad['recon_contacts']
        with self.assertRaises(ValueError):
            decode(json.dumps(bad))
        bad = copy.deepcopy(good)
        record = bad['recon_contacts']['human'][enemy]
        bad['recon_contacts']['human'] = {
            str(i): {**record, 'id': str(i)} for i in range(257)
        }
        with self.assertRaises(ValueError):
            decode(json.dumps(bad))

    def test_bad_contact_fields_geometry_and_timestamps_are_rejected(self):
        op, observer, enemy = stale_fixture()
        good = json.loads(encode(op))
        changes = (
            ('id', 'another-id'), ('side', 'human'), ('side', 'other'),
            ('kind', 'unknown'), ('kind', []), ('pos', [True, 8]),
            ('pos', [24, 8]), ('pos', [10]), ('footprint', [2, 1]),
            ('footprint', [True, 1]), ('last_seen_tick', True),
            ('last_seen_tick', -1), ('last_seen_tick', op.tick + 1),
            ('hp', 60), ('order', ['hold', [10, 8]]),
        )
        for field, value in changes:
            bad = copy.deepcopy(good)
            bad['recon_contacts']['human'][enemy][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                decode(json.dumps(bad))
        for field in ('kind', 'pos', 'footprint', 'last_seen_tick'):
            bad = copy.deepcopy(good)
            del bad['recon_contacts']['human'][enemy][field]
            with self.subTest(missing=field), self.assertRaises(ValueError):
                decode(json.dumps(bad))
        bad = copy.deepcopy(good)
        bad['tick'] = 123
        with self.assertRaises(ValueError):
            decode(json.dumps(bad))

    def test_saved_historical_building_must_fit_whole_footprint(self):
        op, observer, enemy = stale_fixture()
        del op.entities[enemy]
        good = json.loads(encode(op))
        for pos in ([23, 8], [10, 23]):
            bad = copy.deepcopy(good)
            bad['recon_contacts']['human'][enemy].update(kind='factory', pos=pos, footprint=[3, 2])
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                decode(json.dumps(bad))
        bad = copy.deepcopy(good)
        bad['blocked'].append([10, 8])
        with self.assertRaises(ValueError):
            decode(json.dumps(bad))

    def test_legacy_versions_keep_projection_and_reject_recon_fields_and_orders(self):
        for version in range(1, 7):
            with self.subTest(version=version):
                op = Operation(ruleset=version)
                unit = spawn(op, 'human', 'scout', (5, 8))
                before = encode(op)
                self.assertNotIn('contacts', op.view('human'))
                self.assertNotIn('recon_contacts', json.loads(before))
                self.assertEqual(encode(decode(before)), before)
                self.assertNotIn('investigate', {
                    entry['id'] for entry in op.catalogue('human').get('tactical_commands', [])
                })
                with self.assertRaises(ValueError):
                    op.command('human', unit, 'investigate', (10, 8))
                with self.assertRaises(ValueError):
                    tactical_groups.apply(op, 'human', [unit], 'investigate', (10, 8))
                self.assertEqual(encode(op), before)
                bad = json.loads(before)
                bad['recon_contacts'] = {'human': {}, 'android': {}}
                with self.assertRaises(ValueError):
                    decode(json.dumps(bad))
                bad = json.loads(before)
                next(e for e in bad['entities'] if e['id'] == unit)['order'] = ['investigate', [10, 8]]
                with self.assertRaises(ValueError):
                    decode(json.dumps(bad))
        with self.assertRaises(ValueError):
            Operation(ruleset=7)
        bad = json.loads(encode(Operation(ruleset=8)))
        bad.update(version=7, ruleset=7)
        with self.assertRaises(ValueError):
            decode(json.dumps(bad))


class InvestigateOrders022Tests(unittest.TestCase):
    def test_movement_discovers_then_fires_only_from_visible_in_range_snapshot(self):
        op = Operation(ruleset=8)
        unit = spawn(op, 'human', 'rover', (4, 8))
        enemy = spawn(op, 'android', 'harvester', (13, 8))
        op.entities[enemy].hp = 26
        op.command('human', unit, 'investigate', (13, 8))
        self.assertNotIn(enemy, op.visible('human'))
        hits = 0
        discovered = False
        for _ in range(30):
            if op.entities[unit].order == ('hold', (13, 8)):
                break
            visible = op.visible('human')
            before_pos = op.entities[unit].pos
            hp = op.entities[enemy].hp if enemy in op.entities else None
            target_pos = op.entities[enemy].pos if enemy in op.entities else None
            op.step()
            self.assertLessEqual(op._distance(before_pos, op.entities[unit].pos), 1)
            if enemy in op.visible('human'):
                discovered = True
            after_hp = op.entities[enemy].hp if enemy in op.entities else 0
            if hp is not None and after_hp < hp:
                hits += 1
                self.assertIn(enemy, visible)
                self.assertLessEqual(op._distance(before_pos, target_pos), UNITS['rover'][2])
        self.assertTrue(discovered)
        self.assertEqual(hits, 2)
        self.assertNotIn(enemy, op.entities)
        self.assertEqual(op.entities[unit].order, ('hold', (13, 8)))

    def test_investigation_of_old_position_ignores_hidden_target_location_or_death(self):
        op, unit, enemy = stale_fixture()
        left = decode(encode(op))
        right = decode(encode(op))
        left.entities[enemy].pos = (18, 18)
        del right.entities[enemy]
        for current in (left, right):
            with self.assertRaises(ValueError):
                current.command('human', unit, 'attack', enemy)
            current.command('human', unit, 'investigate', (10, 8))
        for _ in range(10):
            left.step()
            right.step()
            self.assertEqual(left.view('human'), right.view('human'))
        self.assertEqual(left.entities[unit].order, ('hold', (10, 8)))
        self.assertEqual(left.view('human')['contacts'], [])

    def test_illegal_investigate_does_not_change_order_or_cooldown(self):
        op = Operation(ruleset=8, blocked=((9, 9),))
        unit = spawn(op, 'human', 'scout', (5, 8))
        civilian = spawn(op, 'human', 'harvester', (5, 9))
        op.command('human', unit, 'hold', None)
        op.entities[unit].ready = 7
        before = encode(op)
        for side, uid, target in (
            ('human', civilian, (8, 8)), ('android', unit, (8, 8)),
            ('human', unit, (True, 8)), ('human', unit, (24, 8)),
            ('human', unit, (9, 9)), ('human', unit, 'android-2'),
        ):
            with self.subTest(side=side, uid=uid, target=target), self.assertRaises(ValueError):
                op.command(side, uid, 'investigate', target)
            self.assertEqual(encode(op), before)
        op.command('human', unit, 'investigate', (8, 8))
        self.assertEqual(op.entities[unit].ready, 7)

    def test_group_rejection_is_atomic_and_armed_group_arrives_at_distinct_slots(self):
        op = Operation(ruleset=8)
        first = spawn(op, 'human', 'scout', (5, 8))
        second = spawn(op, 'human', 'rover', (5, 9))
        civilian = spawn(op, 'human', 'harvester', (4, 9))
        op.command('human', first, 'hold', None)
        before = encode(op)
        for members in ([first, civilian], [first, 'android-2'], [first, first]):
            with self.subTest(members=members), self.assertRaises(ValueError):
                tactical_groups.apply(op, 'human', members, 'investigate', (9, 8))
            self.assertEqual(encode(op), before)
        self.assertEqual(tactical_groups.apply(op, 'human', [first, second], 'investigate', (9, 8)), 2)
        goals = {uid: op.entities[uid].order[1] for uid in (first, second)}
        self.assertEqual(len(set(goals.values())), 2)
        resumed = decode(encode(op))
        for _ in range(10):
            op.step()
            resumed.step()
            self.assertEqual(encode(resumed), encode(op))
        for uid, goal in goals.items():
            self.assertEqual(op.entities[uid].pos, goal)
            self.assertEqual(op.entities[uid].order, ('hold', goal))


if __name__ == '__main__':
    unittest.main()
