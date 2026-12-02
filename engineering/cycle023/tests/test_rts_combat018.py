"""Prepared v4 shots resolve together without a lexical side advantage."""
import hashlib
import json
import unittest
from unittest.mock import patch

from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_operations import Operation


def add(op, side, kind, pos, *, hp=None, ready=0, uid=None):
    original = op._add(side, kind, pos)
    entity = op.entities[original]
    entity.ready = ready
    if hp is not None:
        entity.hp = hp
    if uid is not None:
        del op.entities[original]
        entity.id = uid
        op.entities[uid] = entity
    return entity.id


class SnapshotCombatTests(unittest.TestCase):
    def test_mutual_lethal_shots_ignore_id_spelling_and_insertion(self):
        for ids in (('human-a', 'android-z'), ('zz-left', 'aa-right'), ('a', 'z')):
            for reverse in (False, True):
                with self.subTest(ids=ids, reverse=reverse):
                    op = Operation(ruleset=4)
                    a = add(op, 'human', 'scout', (5, 5), hp=14, uid=ids[0])
                    b = add(op, 'android', 'scout', (6, 5), hp=14, uid=ids[1])
                    op.command('human', a, 'attack', b)
                    op.command('android', b, 'attack', a)
                    if reverse:
                        op.entities = dict(reversed(tuple(op.entities.items())))
                    op.step()
                    self.assertNotIn(a, op.entities)
                    self.assertNotIn(b, op.entities)
                    self.assertIsNone(op.winner)

    def test_all_focus_fire_damage_is_aggregated(self):
        op = Operation(ruleset=4)
        a = add(op, 'human', 'rover', (4, 5))
        b = add(op, 'human', 'rover', (5, 4))
        target = add(op, 'android', 'warden', (6, 5))
        for uid in (a, b):
            op.command('human', uid, 'attack', target)
        op.step()
        self.assertEqual(op.entities[target].hp, 180 - 27 - 27)
        self.assertEqual((op.entities[a].ready, op.entities[b].ready), (4, 4))

    def test_prepared_overkill_shots_both_consume_cooldown(self):
        op = Operation(ruleset=4)
        a = add(op, 'human', 'rover', (4, 5))
        b = add(op, 'human', 'rover', (5, 4))
        target = add(op, 'android', 'scout', (6, 5), hp=13)
        for uid in (a, b):
            op.command('human', uid, 'attack', target)
        op.step()
        self.assertNotIn(target, op.entities)
        self.assertEqual((op.entities[a].ready, op.entities[b].ready), (4, 4))

    def test_not_ready_dying_shooter_does_not_get_a_free_reply(self):
        for first, second in (('human', 'android'), ('android', 'human')):
            with self.subTest(first=first):
                op = Operation(ruleset=4)
                a = add(op, first, 'scout', (5, 5), hp=14)
                b = add(op, second, 'scout', (6, 5), hp=14, ready=2)
                op.command(first, a, 'attack', b)
                op.command(second, b, 'attack', a)
                op.step()
                self.assertEqual(op.entities[a].hp, 14)
                self.assertNotIn(b, op.entities)

    def test_different_weapon_cooldowns_advance_independently(self):
        op = Operation(ruleset=4)
        scout = add(op, 'human', 'scout', (5, 5))
        rover = add(op, 'android', 'rover', (6, 5))
        op.command('human', scout, 'attack', rover)
        op.command('android', rover, 'attack', scout)
        observed = []
        for _ in range(4):
            op.step()
            observed.append((op.entities[scout].hp, op.entities[rover].hp))
        self.assertEqual(observed, [(47, 116), (47, 116), (47, 112), (34, 112)])

    def test_arriving_inside_range_cannot_be_shot_until_next_tick(self):
        op = Operation(ruleset=4)
        shooter = add(op, 'human', 'scout', (5, 5), uid='z-shooter')
        runner = add(op, 'android', 'scout', (8, 5), uid='a-runner')
        op.command('human', shooter, 'hold', None)
        op.command('android', runner, 'move', (7, 5))
        op.step()
        self.assertEqual(op.entities[runner].pos, (7, 5))
        self.assertEqual(op.entities[runner].hp, 60)
        op.step()
        self.assertEqual(op.entities[runner].hp, 46)

    def test_leaving_range_does_not_cancel_an_already_prepared_shot(self):
        op = Operation(ruleset=4)
        shooter = add(op, 'human', 'scout', (5, 5), uid='z-shooter')
        runner = add(op, 'android', 'scout', (7, 5), uid='a-runner')
        op.command('human', shooter, 'hold', None)
        op.command('android', runner, 'move', (8, 5))
        op.step()
        self.assertEqual(op.entities[runner].hp, 46)
        self.assertEqual(op.entities[runner].pos, (8, 5))
        self.assertEqual(op.entities[shooter].pos, (5, 5))

    def test_explicit_pursuit_uses_the_observed_start_position(self):
        op = Operation(ruleset=4)
        shooter = add(op, 'human', 'scout', (5, 5), uid='z-shooter')
        runner = add(op, 'android', 'scout', (8, 5), uid='a-runner')
        op.command('human', shooter, 'attack', runner)
        op.command('android', runner, 'move', (7, 5))
        op.step()
        # It was outside weapon range at snapshot time. The pursuit takes a
        # step towards its then-observed location even though the runner moved.
        self.assertEqual(op.entities[shooter].pos, (6, 5))
        self.assertEqual(op.entities[runner].pos, (7, 5))
        self.assertEqual(op.entities[runner].hp, 60)

    def test_visibility_is_required_for_explicit_and_automatic_fire(self):
        for command, target_kind in (('attack', 'entity'), ('hold', 'none')):
            with self.subTest(command=command):
                op = Operation(ruleset=4)
                shooter = add(op, 'human', 'scout', (5, 5))
                target = add(op, 'android', 'scout', (6, 5))
                op.command('human', shooter, command, target if target_kind == 'entity' else None)
                visible = op.visible
                own = frozenset(e.id for e in op.entities.values() if e.side == 'human')
                with patch.object(op, 'visible', side_effect=lambda side: own if side == 'human' else visible(side)):
                    op.step()
                self.assertEqual(op.entities[target].hp, 60)
                self.assertEqual(op.entities[shooter].ready, 0)
                if command == 'attack':
                    self.assertIsNone(op.entities[shooter].order)

    def test_dying_carrier_loses_cargo_once_before_it_can_unload(self):
        op = Operation(ruleset=4)
        refinery = add(op, 'human', 'refinery', (2, 1))
        miner = add(op, 'human', 'harvester', (3, 1), hp=13, uid='a-carrier')
        attacker = add(op, 'android', 'warden', (4, 1), uid='z-attacker')
        carrier = op.entities[miner]
        carrier.cargo = 20
        carrier.cargo_state = 'unloading'
        carrier.unload_remaining = 1
        carrier.delivery_target = refinery
        carrier.harvest_target = (3, 3)
        carrier.order = ('return', refinery)
        op.logistics_totals['human']['extracted'] = 20
        op.deposits[(3, 3)] -= 20
        op.command('android', attacker, 'attack', miner)
        credits = op.credits['human']
        op.step()
        self.assertNotIn(miner, op.entities)
        self.assertEqual(op.logistics_totals['human'], {'extracted': 20, 'delivered': 0, 'lost': 20})
        self.assertEqual(op.credits['human'], credits)
        op.step()
        self.assertEqual(op.logistics_totals['human']['lost'], 20)

    def test_generator_destroyed_in_shot_phase_pauses_surviving_unload(self):
        op = Operation(ruleset=4)
        generator = add(op, 'human', 'generator', (1, 2), hp=45)
        refinery = add(op, 'human', 'refinery', (2, 1))
        add(op, 'human', 'factory', (2, 2))
        miner = add(op, 'human', 'harvester', (3, 1), uid='a-carrier')
        attacker = add(op, 'android', 'warden', (1, 3), uid='z-attacker')
        carrier = op.entities[miner]
        carrier.cargo = 5
        carrier.cargo_state = 'unloading'
        carrier.unload_remaining = 1
        carrier.delivery_target = refinery
        carrier.order = ('return', refinery)
        op.logistics_totals['human']['extracted'] = 5
        op.command('android', attacker, 'attack', generator)
        op.step()
        self.assertNotIn(generator, op.entities)
        self.assertEqual(carrier.cargo_state, 'waiting_power')
        self.assertEqual(carrier.unload_remaining, 1)
        self.assertEqual(carrier.cargo, 5)
        self.assertEqual(op.credits['human'], 260)

    def test_finished_production_precedes_fire_and_factory_queue_is_removed(self):
        op = Operation(ruleset=4)
        add(op, 'human', 'generator', (1, 2))
        add(op, 'human', 'refinery', (2, 1))
        factory = add(op, 'human', 'factory', (2, 2), hp=45)
        attacker = add(op, 'android', 'warden', (3, 3))
        op.queues[factory] = [['scout', 1]]
        op.command('android', attacker, 'attack', factory)
        op.step()
        self.assertNotIn(factory, op.entities)
        self.assertNotIn(factory, op.queues)
        scout = next(e for e in op.entities.values() if e.side == 'human' and e.kind == 'scout')
        self.assertEqual(scout.ready, 2)

    def test_mutual_hq_destruction_draws_and_stops_economy_and_capture(self):
        op = Operation(ruleset=4)
        hqs = {e.side: e.id for e in op.entities.values()}
        for uid in hqs.values():
            op.entities[uid].hp = 45
        a = add(op, 'human', 'warden', (22, 21))
        b = add(op, 'android', 'warden', (1, 2))
        miner = add(op, 'human', 'harvester', (3, 2))
        op.command('human', miner, 'harvest', (3, 3))
        guard = add(op, 'human', 'scout', op.objective)
        op.command('human', guard, 'hold', None)
        op.capture['human'] = 14
        op.command('human', a, 'attack', hqs['android'])
        op.command('android', b, 'attack', hqs['human'])
        op.step()
        self.assertEqual(op.winner, 'draw')
        self.assertTrue(all(uid not in op.entities for uid in hqs.values()))
        self.assertEqual(op.entities[miner].cargo, 0)
        self.assertEqual(op.deposits[(3, 3)], 180)
        self.assertEqual(op.capture['human'], 14)
        final = encode(op)
        op.step()
        self.assertEqual(encode(op), final)

    def test_single_hq_destruction_still_awards_the_opposing_side(self):
        for side, other in (('human', 'android'), ('android', 'human')):
            with self.subTest(side=side):
                op = Operation(ruleset=4)
                hq = next(e for e in op.entities.values() if e.side == other)
                hq.hp = 45
                x, y = hq.pos
                attacker = add(op, side, 'warden', (x, y - 1) if y > 1 else (x, y + 1))
                op.command(side, attacker, 'attack', hq.id)
                op.step()
                self.assertEqual(op.winner, side)
                self.assertNotIn(hq.id, op.entities)

    def test_dead_guards_cannot_finish_a_capture(self):
        op = Operation(ruleset=4)
        a = add(op, 'human', 'scout', (11, 12), hp=14)
        b = add(op, 'android', 'scout', (12, 12), hp=14)
        op.command('human', a, 'hold', None)
        op.command('android', b, 'hold', None)
        op.capture['human'] = 14
        op.step()
        self.assertEqual(op.capture, {'human': 0, 'android': 0})
        self.assertIsNone(op.winner)

    def test_published_v1_v2_v3_checkpoint_and_view_histories_are_unchanged(self):
        # Digests were generated in the restored, hash-verified cycle017 tree,
        # before editing the cycle018 implementation. Each covers 41 states.
        expected = {
            1: '05107a160125ca5cdf2233dd2e065e16dd29bd12f129d677f6dede83ad60bf5c',
            2: '6e1433aa30d81b4b557e9ac81fa126add3c83f9b188e8d548b99e5ef1c191f02',
            3: 'e79cdada5a8f4ca3dc7c94707e76fe98a9f6863e084387a32dc1997b8380c037',
        }
        for version, digest in expected.items():
            with self.subTest(version=version):
                op = Operation(ruleset=version)
                history = []
                def record():
                    history.append({'checkpoint': encode(op), 'human': op.view('human'),
                                    'android': op.view('android')})
                def step():
                    op.step()
                    record()
                record()
                for kind, pos, duration in (('generator', (1, 2), 2), ('refinery', (2, 1), 3),
                                            ('factory', (2, 2), 4)):
                    factory = op.build('human', kind, pos)
                    record()
                    for _ in range(duration):
                        step()
                op.train('human', factory, 'harvester')
                record()
                step()
                step()
                miner = next(e.id for e in op.entities.values() if e.kind == 'harvester')
                op.command('human', miner, 'harvest', (3, 3))
                a = op._add('human', 'rover', (10, 12))
                b = op._add('android', 'scout', (12, 12))
                c = op._add('human', 'warden', (13, 8))
                d = op._add('android', 'rover', (13, 10))
                op.command('human', a, 'attack', b)
                op.command('android', b, 'attack', a)
                op.command('human', c, 'attack', d)
                op.command('android', d, 'attack', c)
                record()
                for _ in range(24):
                    step()
                self.assertEqual(len(history), 41)
                self.assertEqual(hashlib.sha256(json.dumps(history, sort_keys=True,
                                 separators=(',', ':')).encode()).hexdigest(), digest)


if __name__ == '__main__':
    unittest.main()
