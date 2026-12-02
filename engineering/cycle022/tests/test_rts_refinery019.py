"""Single-slot service, physical FIFO, interruptions and checkpoint invariants.

These isolated fixtures preplace carriers and account their cargo against finite
ore. They test service behavior, not an ordinary paid build order or AI balance.
"""
from copy import deepcopy
import hashlib
import json
import unittest

from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import planetary_logistics as logistics
from pulsarark_lab import refinery_service as service
from pulsarark_lab.battle_state import encode, decode


class RefineryServiceTests(unittest.TestCase):
    @staticmethod
    def placed(op, side, kind, pos):
        uid = op._add(side, kind, pos)
        unit = op.entities[uid]
        unit.ready = op.tick
        return unit

    def loaded(self, op, pos, amount=7, side='human', name=None):
        unit = self.placed(op, side, 'harvester', pos)
        if name is not None:
            del op.entities[unit.id]
            unit.id = name
            op.entities[name] = unit
        unit.cargo = amount
        source = (3, 3) if side == 'human' else (op.size - 4, op.size - 4)
        op.deposits[source] -= amount
        op.logistics_totals[side]['extracted'] += amount
        return unit

    def fixture(self, *, first=(5, 6), second=(6, 5), names=(None, None), reverse=False):
        op = Operation(ruleset=5)
        ref = self.placed(op, 'human', 'refinery', (6, 6))
        a = self.loaded(op, first, 7, name=names[0])
        b = self.loaded(op, second, 11, name=names[1])
        for unit in (a, b):
            op.command('human', unit.id, 'return', ref.id)
        if reverse:
            op.entities = dict(reversed(tuple(op.entities.items())))
        return op, ref, a, b

    def conserved(self, op):
        for side in ('human', 'android'):
            totals = op.logistics_totals[side]
            held = sum(e.cargo for e in op.entities.values() if e.side == side)
            self.assertEqual(totals['extracted'], totals['delivered'] + totals['lost'] + held)

    def step(self, op, count=1):
        for _ in range(count):
            op.step()
            self.conserved(op)

    def test_same_tick_arrivals_use_geometry_and_one_slot_independent_of_names(self):
        for names in ((None, None), ('zzz-carrier', 'aaa-carrier')):
            for reverse in (False, True):
                with self.subTest(names=names, reverse=reverse):
                    op, ref, a, b = self.fixture(names=names, reverse=reverse)
                    self.step(op)
                    self.assertEqual(op.refinery_queues, {ref.id: [a.id, b.id]})
                    self.assertEqual((a.unload_remaining, b.unload_remaining), (1, 0))
                    self.assertEqual(b.cargo_state, 'waiting_queue')
                    self.step(op)
                    self.assertEqual(op.credits['human'], 267)
                    self.assertEqual((a.cargo, b.cargo, b.unload_remaining), (0, 11, 0))
                    self.step(op)
                    self.assertEqual(b.unload_remaining, 1)
                    self.step(op)
                    self.assertEqual(op.credits['human'], 278)
                    self.assertEqual(op.refinery_queues, {})
                    self.step(op, 5)
                    self.assertEqual(op.credits['human'], 278)

    def test_an_older_arrival_precedes_a_later_lower_position(self):
        op, ref, older, later = self.fixture(first=(8, 6), second=(5, 4))
        self.placed(op, 'human', 'factory', (10, 10))  # No generator: service pauses.
        self.step(op)
        self.assertEqual(op.refinery_queues[ref.id], [older.id])
        for _ in range(8):
            if later.id in op.refinery_queues.get(ref.id, ()):
                break
            self.step(op)
        self.assertLess(later.pos, older.pos)
        self.assertEqual(op.refinery_queues[ref.id], [older.id, later.id])
        self.assertEqual(op.credits['human'], 260)
        self.placed(op, 'human', 'generator', (4, 4))
        self.step(op, 2)
        self.assertEqual((older.cargo, later.cargo, later.unload_remaining), (0, 11, 0))

    def test_arriving_move_cannot_unload_in_the_same_tick(self):
        op = Operation(ruleset=5)
        ref = self.placed(op, 'human', 'refinery', (6, 6))
        unit = self.loaded(op, (5, 5))
        op.command('human', unit.id, 'return', ref.id)
        self.step(op)
        self.assertIn(unit.pos, ((5, 6), (6, 5)))
        self.assertEqual((unit.cargo, unit.unload_remaining), (7, 0))
        self.assertEqual(op.refinery_queues, {})
        self.step(op)
        self.assertEqual((unit.cargo, unit.unload_remaining), (7, 1))
        self.step(op)
        self.assertEqual((unit.cargo, op.credits['human']), (0, 267))

    def test_far_edge_of_footprint_is_a_valid_service_position(self):
        op = Operation(ruleset=5)
        ref = self.placed(op, 'human', 'refinery', (6, 6))
        unit = self.loaded(op, (8, 7))
        op.command('human', unit.id, 'return', ref.id)
        self.step(op)
        self.assertEqual(unit.pos, (8, 7))
        self.assertEqual(unit.unload_remaining, 1)
        self.step(op)
        self.assertEqual(op.credits['human'], 267)

    def test_manual_stop_hold_and_move_release_head_without_losing_cargo(self):
        for kind, target in (('stop', None), ('hold', None), ('move', (4, 6))):
            with self.subTest(kind=kind):
                op, ref, a, b = self.fixture()
                self.step(op)
                op.command('human', a.id, kind, target)
                self.assertEqual(op.refinery_queues[ref.id], [b.id])
                self.assertEqual((a.cargo, a.unload_remaining), (7, 0))
                self.step(op)
                self.assertEqual((b.unload_remaining, op.credits['human']), (1, 260))
                self.step(op)
                self.assertEqual(op.credits['human'], 271)
                self.assertEqual(a.cargo, 7)

    def test_reassignment_to_another_refinery_restarts_progress(self):
        op, ref, a, b = self.fixture()
        other = self.placed(op, 'human', 'refinery', (3, 6))
        self.step(op)
        self.assertEqual(a.unload_remaining, 1)
        a.harvest_target = (3, 3)
        op.command('human', a.id, 'return', other.id)
        self.assertEqual(op.refinery_queues[ref.id], [b.id])
        self.assertEqual((a.cargo, a.unload_remaining, a.harvest_target), (7, 0, (3, 3)))
        self.step(op)
        self.assertEqual((a.unload_remaining, b.unload_remaining), (1, 1))
        self.assertEqual(op.credits['human'], 260)
        self.step(op)
        self.assertEqual(op.credits['human'], 278)
        self.assertEqual(a.order, ('harvest', (3, 3)))

    def test_new_harvest_job_releases_service_place(self):
        op, ref, a, b = self.fixture()
        self.step(op)
        op.command('human', a.id, 'harvest', (3, 3))
        self.assertEqual(op.refinery_queues[ref.id], [b.id])
        self.assertEqual((a.cargo, a.unload_remaining), (7, 0))
        self.step(op)
        self.assertEqual(b.unload_remaining, 1)
        self.assertEqual(op.credits['human'], 260)

    def test_rejected_return_does_not_discard_place_or_progress(self):
        op, ref, a, b = self.fixture()
        self.step(op)
        foreign = self.placed(op, 'android', 'refinery', (10, 6))
        before = deepcopy((op.entities, op.refinery_queues, op.credits, op.logistics_totals))
        for target in (foreign.id, 'missing', ref.pos, b.id):
            with self.subTest(target=target), self.assertRaises(ValueError):
                op.command('human', a.id, 'return', target)
            self.assertEqual((op.entities, op.refinery_queues, op.credits, op.logistics_totals), before)

    def test_power_failure_preserves_fifo_and_partial_unload(self):
        op, ref, a, b = self.fixture()
        self.placed(op, 'human', 'factory', (10, 10))
        generator = self.placed(op, 'human', 'generator', (4, 4))
        self.step(op)
        del op.entities[generator.id]
        self.step(op, 4)
        self.assertEqual(op.refinery_queues[ref.id], [a.id, b.id])
        self.assertEqual((a.cargo_state, a.unload_remaining, b.unload_remaining), ('waiting_power', 1, 0))
        self.assertEqual(op.credits['human'], 260)
        self.placed(op, 'human', 'generator', (4, 4))
        self.step(op)
        self.assertEqual((op.credits['human'], b.unload_remaining), (267, 0))
        self.step(op, 2)
        self.assertEqual(op.credits['human'], 278)

    def test_killed_head_is_removed_before_service_and_cargo_is_lost_once(self):
        op, ref, a, b = self.fixture()
        self.step(op)
        attacker = self.placed(op, 'android', 'rover', (4, 6))
        a.hp = 1
        op.command('android', attacker.id, 'attack', a.id)
        self.step(op)
        self.assertNotIn(a.id, op.entities)
        self.assertEqual(op.refinery_queues[ref.id], [b.id])
        self.assertEqual((b.unload_remaining, op.credits['human']), (1, 260))
        self.assertEqual(op.logistics_totals['human']['lost'], 7)
        self.step(op)
        self.assertEqual(op.credits['human'], 271)
        self.assertEqual(op.logistics_totals['human']['lost'], 7)

    def test_destroyed_receiver_clears_queue_and_live_cargo_reroutes(self):
        op, ref, a, b = self.fixture()
        self.step(op)
        attacker = self.placed(op, 'android', 'warden', (4, 6))
        ref.hp = 1
        op.command('android', attacker.id, 'attack', ref.id)
        self.step(op)
        self.assertNotIn(ref.id, op.entities)
        self.assertEqual(op.refinery_queues, {})
        self.assertEqual((a.cargo, b.cargo, a.unload_remaining), (7, 11, 0))
        self.assertEqual(a.cargo_state, 'waiting_refinery')
        other = self.placed(op, 'human', 'refinery', (10, 6))
        for _ in range(35):
            self.step(op)
            if a.cargo == b.cargo == 0:
                break
        self.assertEqual(op.credits['human'], 278)
        self.assertEqual(op.logistics_totals['human']['lost'], 0)
        self.assertIn(other.id, op.entities)

    def test_fully_occupied_perimeter_waits_then_resumes_after_an_exit_opens(self):
        op = Operation(ruleset=5)
        ref = self.placed(op, 'human', 'refinery', (6, 6))
        unit = self.loaded(op, (4, 6))
        blockers = [self.placed(op, 'human', 'scout', p)
                    for p in ((5, 6), (5, 7), (6, 5), (7, 5), (8, 6), (8, 7), (6, 8), (7, 8))]
        op.command('human', unit.id, 'return', ref.id)
        self.step(op, 3)
        self.assertEqual(unit.cargo_state, 'waiting_route')
        self.assertEqual((unit.cargo, op.credits['human']), (7, 260))
        op.command('human', blockers[0].id, 'move', (4, 5))
        for _ in range(15):
            self.step(op)
            if unit.cargo == 0:
                break
        self.assertEqual(op.credits['human'], 267)

    def test_hidden_distant_blocker_does_not_change_delivery_planning(self):
        states = []
        for hidden in (False, True):
            op = Operation(ruleset=5)
            ref = self.placed(op, 'human', 'refinery', (20, 6))
            unit = self.loaded(op, (5, 6))
            if hidden:
                enemy = self.placed(op, 'android', 'generator', (10, 6))
                self.assertNotIn(enemy.id, op.visible('human'))
            op.command('human', unit.id, 'return', ref.id)
            self.step(op)
            states.append((unit.pos, unit.cargo_state, unit.cargo, unit.unload_remaining, unit.delivery_target))
        self.assertEqual(states[0], states[1])
        self.assertEqual(states[0][0], (6, 6))

    def test_two_refineries_each_serve_one_carrier_in_parallel(self):
        op, ref, a, b = self.fixture()
        other = self.placed(op, 'human', 'refinery', (9, 6))
        c = self.loaded(op, (8, 6), 13)
        d = self.loaded(op, (9, 5), 17)
        for unit in (c, d):
            op.command('human', unit.id, 'return', other.id)
        self.step(op)
        self.assertEqual([a.unload_remaining, b.unload_remaining, c.unload_remaining, d.unload_remaining], [1, 0, 1, 0])
        self.step(op)
        self.assertEqual(op.credits['human'], 280)
        self.assertEqual((b.unload_remaining, d.unload_remaining), (0, 0))
        self.step(op, 2)
        self.assertEqual(op.credits['human'], 308)

    def test_refinery_and_cargo_projection_are_owned_and_copied(self):
        op, ref, a, b = self.fixture()
        foreign = self.placed(op, 'android', 'refinery', (9, 6))
        other = self.loaded(op, (8, 6), 13, side='android')
        op.command('android', other.id, 'return', foreign.id)
        self.step(op)
        view = op.view('human')
        entities = {entry['id']: entry for entry in view['entities']}
        self.assertIn(foreign.id, entities)
        self.assertIn(other.id, entities)
        self.assertNotIn('service', entities[foreign.id])
        self.assertNotIn('cargo', entities[other.id])
        self.assertEqual(entities[ref.id]['service']['queue'], [a.id, b.id])
        self.assertEqual(entities[b.id]['cargo']['queue_position'], 2)
        self.assertEqual(entities[b.id]['cargo']['queue_length'], 2)
        self.assertEqual(view['catalogue']['logistics']['unload_slots'], 1)
        self.assertEqual(view['catalogue']['logistics']['queue_policy'], 'arrival_fifo')
        entities[ref.id]['service']['queue'].clear()
        self.assertEqual(op.refinery_queues[ref.id], [a.id, b.id])

    def test_preparing_or_serving_twice_does_not_advance_same_tick(self):
        op, ref, a, b = self.fixture()
        self.step(op)
        logistics.prepare_tick(op)
        logistics.tick(op, a)
        self.assertEqual((a.unload_remaining, op.credits['human']), (1, 260))
        self.step(op)
        logistics.prepare_tick(op)
        logistics.tick(op, b)
        self.assertEqual((b.unload_remaining, op.credits['human']), (0, 267))

    def test_saved_queue_validation_rejects_bad_members_and_preserves_input(self):
        op, ref, a, b = self.fixture()
        self.step(op)
        before = deepcopy(op.refinery_queues)
        for queues in (None, [], {ref.id: []}, {'missing': [a.id]},
                       {ref.id: [a.id, a.id]}, {ref.id: ['missing']}, {}):
            with self.subTest(queues=queues), self.assertRaises(ValueError):
                service.validate_saved(op, queues)
            self.assertEqual(op.refinery_queues, before)
        result = service.validate_saved(op, before)
        result[ref.id].clear()
        self.assertEqual(op.refinery_queues, before)
        for change in ('position', 'ready', 'receiver', 'second_progress'):
            copy = deepcopy(op)
            if change == 'position': copy.entities[a.id].pos = (10, 10)
            elif change == 'ready': copy.entities[a.id].ready = copy.tick + 1
            elif change == 'receiver': copy.entities[a.id].delivery_target = 'missing'
            else: copy.entities[b.id].unload_remaining = 1
            with self.subTest(change=change), self.assertRaises(ValueError):
                service.validate_saved(copy, copy.refinery_queues)

    def test_checkpoint_restores_fifo_and_paused_head_exactly(self):
        op, ref, a, b = self.fixture()
        self.placed(op, 'human', 'factory', (10, 10))
        gen = self.placed(op, 'human', 'generator', (4, 4))
        self.step(op)
        del op.entities[gen.id]
        self.step(op)
        saved = encode(op)
        restored = decode(saved)
        self.assertEqual(encode(restored), saved)
        self.assertEqual(restored.refinery_queues, {ref.id: [a.id, b.id]})
        for sim in (op, restored):
            sim.build('human', 'generator', (0, 1))
        for _ in range(20):
            self.step(op)
            self.step(restored)
            self.assertEqual(encode(op), encode(restored))
            self.assertEqual(op.view('human'), restored.view('human'))
        self.assertEqual(op.logistics_totals['human']['delivered'], 18)


class LegacyRefineryTrajectories(unittest.TestCase):
    def test_published_018_v3_v4_two_carrier_trajectories_are_unchanged(self):
        expected = {
            3: '726d3640cba1036685c59ed8e51f1492d4f0510075bfbe4ea52b63444773f905',
            4: '6fd53aabc0f6bdf6b6b5276d294dd73aa185017f2a9ba69fdd2f75fff3112cde',
        }
        for version, digest in expected.items():
            op = Operation(ruleset=version)
            ref = op._add('human', 'refinery', (2, 1))
            op.entities[ref].ready = 0
            for pos in ((3, 2), (2, 3)):
                uid = op._add('human', 'harvester', pos)
                op.command('human', uid, 'harvest', (3, 3))
            records = []
            for _ in range(41):
                records.append([encode(op), op.view('human'), op.view('android')])
                op.step()
            actual = hashlib.sha256(json.dumps(records, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            self.assertEqual(actual, digest)


if __name__ == '__main__':
    unittest.main()
