"""Path-aware assistance, fog independence and funded miner replacement."""
import unittest

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import Operation, UNITS
from pulsarark_lab import planetary_autopilot as ai


class ReachableOrdersTests(unittest.TestCase):
    def operation(self):
        op = Operation(size=16)
        op.credits['human'] = 0  # These fixtures exercise tactical decisions only.
        return op

    def test_harvester_chooses_shorter_actual_route(self):
        op = self.operation()
        op.blocked = frozenset((4, y) for y in range(15))
        op.deposits = {(5, 6): 25, (3, 10): 25}
        uid = op._add('human', 'harvester', (3, 6))
        op._add('human', 'refinery', (2, 6))
        self.assertEqual(ai.apply(op, 'assist'), 1)
        self.assertEqual(op.entities[uid].order, ('harvest', (3, 10)))
        for _ in range(4):
            op.step()
        self.assertEqual(op.credits['human'], 5)
        self.assertEqual(op.deposits[(5, 6)], 25)

    def test_harvester_skips_an_enclosed_deposit(self):
        op = self.operation()
        op.deposits = {(5, 6): 25, (3, 10): 25}
        op.blocked = frozenset(op._neighbors((5, 6)))
        uid = op._add('human', 'harvester', (3, 6))
        ai.apply(op, 'assist')
        self.assertEqual(op.entities[uid].order, ('harvest', (3, 10)))

    def test_attack_skips_enemy_without_reachable_firing_position(self):
        op = self.operation()
        uid = op._add('human', 'scout', (3, 7))
        nearest = op._add('android', 'scout', (6, 7))
        reachable = op._add('android', 'scout', (3, 11))
        op.blocked = frozenset((6 + dx, 7 + dy)
                               for dx in range(-2, 3) for dy in range(-2, 3)
                               if 0 < abs(dx) + abs(dy) <= 2)
        self.assertIn(nearest, op.visible('human'))
        self.assertIn(reachable, op.visible('human'))
        ai.apply(op, 'assist')
        self.assertEqual(op.entities[uid].order, ('attack', reachable))
        for _ in range(3):
            op.step()
        self.assertLess(op.entities[reachable].hp, UNITS['scout'][1])
        self.assertEqual(op.entities[nearest].hp, UNITS['scout'][1])

    def test_visible_enemy_in_range_does_not_require_free_target_cell(self):
        op = self.operation()
        uid = op._add('human', 'scout', (4, 5))
        enemy = op._add('android', 'scout', (6, 5))
        ai.apply(op, 'assist')
        self.assertEqual(op.entities[uid].order, ('attack', enemy))
        op.step()
        self.assertEqual(op.entities[enemy].hp, 52)

    def test_auto_replaces_move_to_occupied_objective_slot(self):
        op = self.operation()
        uid = op._add('human', 'scout', (4, 6))
        old_goal = (7, 8)
        op._add('human', 'harvester', old_goal)
        op.command('human', uid, 'move', old_goal)
        self.assertEqual(ai.apply(op, 'auto', 1), 1)
        self.assertNotEqual(op.entities[uid].order, ('move', old_goal))
        self.assertEqual(op.entities[uid].order[0], 'move')
        self.assertLessEqual(op._distance(op.entities[uid].order[1], op.objective), 1)

    def test_assist_preserves_unreachable_order(self):
        op = self.operation()
        uid = op._add('human', 'scout', (4, 6))
        old_goal = (7, 8)
        op._add('human', 'harvester', old_goal)
        op.command('human', uid, 'move', old_goal)
        ai.apply(op, 'assist')
        self.assertEqual(op.entities[uid].order, ('move', old_goal))
        self.assertEqual(op.credits['human'], 0)

    def test_auto_replaces_exhausted_harvest_with_reachable_deposit(self):
        op = self.operation()
        op.deposits = {(3, 3): 0, (3, 6): 20}
        uid = op._add('human', 'harvester', (2, 3))
        op.command('human', uid, 'harvest', (3, 3))
        self.assertEqual(ai.apply(op, 'auto', 1), 1)
        self.assertEqual(op.entities[uid].order, ('harvest', (3, 6)))

    def test_auto_replaces_unreachable_attack_with_objective_order(self):
        op = self.operation()
        uid = op._add('human', 'scout', (3, 7))
        enemy = op._add('android', 'scout', (6, 7))
        op.command('human', uid, 'attack', enemy)
        op.blocked = frozenset((6 + dx, 7 + dy)
                               for dx in range(-2, 3) for dy in range(-2, 3)
                               if 0 < abs(dx) + abs(dy) <= 2)
        ai.apply(op, 'auto')
        self.assertEqual(op.entities[uid].order[0], 'move')
        self.assertLessEqual(op._distance(op.entities[uid].order[1], op.objective), 1)

    def test_trapped_unit_holds_using_a_counted_normal_command(self):
        op = self.operation()
        uid = op._add('human', 'scout', (4, 6))
        op.blocked = frozenset(op._neighbors((4, 6)))
        op.command('human', uid, 'move', op.objective)
        before = encode(op)
        self.assertEqual(ai.apply(op, 'auto', 0), 0)
        self.assertEqual(encode(op), before)
        self.assertEqual(ai.apply(op, 'auto', 1), 1)
        self.assertEqual(op.entities[uid].order, ('move', (4, 6)))
        op.step()
        self.assertIsNone(op.entities[uid].order)
        self.assertEqual(ai.apply(op, 'auto'), 0)

    def test_hidden_occupants_do_not_change_decisions(self):
        for mode in ('assist', 'auto'):
            with self.subTest(mode=mode):
                left = self.operation()
                uid = left._add('human', 'scout', (2, 4))
                # Both alternatives are outside all friendly sight, but the
                # first occupies a candidate objective destination.
                hidden = left._add('android', 'scout', (7, 8))
                right = decode(encode(left))
                right.entities[hidden].pos = (12, 12)
                self.assertNotIn(hidden, left.visible('human'))
                self.assertNotIn(hidden, right.visible('human'))
                self.assertEqual(left.view('human'), right.view('human'))
                self.assertEqual(ai.apply(left, mode), ai.apply(right, mode))
                self.assertEqual(left.entities[uid].order, right.entities[uid].order)
                self.assertEqual(left.credits, right.credits)

    def test_replanning_is_identical_after_checkpoint_restore(self):
        op = self.operation()
        uid = op._add('human', 'scout', (4, 6))
        op._add('human', 'harvester', (7, 8))
        op.command('human', uid, 'move', (7, 8))
        restored = decode(encode(op))
        for _ in range(5):
            self.assertEqual(ai.apply(op, 'auto', 2), ai.apply(restored, 'auto', 2))
            op.step()
            restored.step()
            self.assertEqual(encode(op), encode(restored))

    def test_dead_attack_target_uses_normal_tick_to_clear_before_retarget(self):
        op = self.operation()
        uid = op._add('human', 'scout', (4, 5))
        enemy = op._add('android', 'scout', (6, 5))
        next_enemy = op._add('android', 'scout', (4, 7))
        op.command('human', uid, 'attack', enemy)
        del op.entities[enemy]
        self.assertEqual(ai.apply(op, 'auto'), 0)
        self.assertEqual(op.entities[uid].order, ('attack', enemy))
        op.step()
        self.assertIsNone(op.entities[uid].order)
        self.assertEqual(op.entities[next_enemy].hp, 60)
        self.assertEqual(ai.apply(op, 'auto'), 1)
        self.assertEqual(op.entities[uid].order, ('attack', next_enemy))
        op.step()
        self.assertEqual(op.entities[next_enemy].hp, 52)


class RecoveryBudgetTests(unittest.TestCase):
    def economy_fixture(self):
        op = Operation()
        op._add('human', 'generator', (0, 1))
        op._add('human', 'refinery', (1, 0))
        factory = op._add('human', 'factory', (2, 1))
        miner = op._add('human', 'harvester', (3, 3))
        op.command('human', miner, 'harvest', (3, 3))
        op.tick = 3
        return op, factory, miner

    def test_critical_last_miner_keeps_replacement_funded(self):
        op, factory, miner = self.economy_fixture()
        op.credits['human'] = 60
        enemy = op._add('android', 'scout', (4, 3))
        op.entities[miner].hp = 8
        op.command('android', enemy, 'attack', miner)
        ai.apply(op, 'auto')
        self.assertEqual(op.credits['human'], 60)
        self.assertFalse(op.queues.get(factory))
        op.step()
        self.assertNotIn(miner, op.entities)
        ai.apply(op, 'auto')
        self.assertEqual(op.queues[factory][0][0], 'harvester')
        self.assertEqual(op.credits['human'], 25)  # Replacement uses the reserved ordinary price.

    def test_healthy_miner_does_not_delay_initial_defence(self):
        op, factory, miner = self.economy_fixture()
        op.credits['human'] = 40
        ai.apply(op, 'auto')
        self.assertEqual(op.queues[factory][0][0], 'scout')
        self.assertEqual(op.credits['human'], 10)

    def test_damaged_economy_keeps_miner_reserve_before_rebuilding(self):
        op, factory, miner = self.economy_fixture()
        refinery = next(e.id for e in op.entities.values()
                        if e.side == 'human' and e.kind == 'refinery')
        del op.entities[refinery]
        op.credits['human'] = 80
        enemy = op._add('android', 'scout', (4, 3))
        op.entities[miner].hp = 8
        op.command('android', enemy, 'attack', miner)
        ai.apply(op, 'auto')
        self.assertFalse(any(e.side == 'human' and e.kind == 'refinery'
                             for e in op.entities.values()))
        self.assertGreaterEqual(op.credits['human'], UNITS['harvester'][0])

    def test_paid_replacement_does_not_reserve_twice(self):
        op, factory, miner = self.economy_fixture()
        op.credits['human'] = 65
        second = op._add('human', 'factory', (2, 2))
        # More production also needs the ordinary power budget.
        op._add('human', 'generator', (0, 2))
        del op.entities[miner]
        ai.apply(op, 'auto')
        queued = [entry[0] for queue in op.queues.values() for entry in queue]
        self.assertEqual(queued.count('harvester'), 1)
        self.assertEqual(queued.count('scout'), 1)
        self.assertEqual(op.credits['human'], 0)

    def test_infrastructure_does_not_consume_unfunded_miner_reserve(self):
        op = Operation()
        op.credits['human'] = 70
        before = encode(op)
        self.assertEqual(ai.apply(op, 'auto'), 0)
        self.assertEqual(encode(op), before)


if __name__ == '__main__':
    unittest.main()
