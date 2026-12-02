"""Manual v4 Stop, Hold and Attack-move share ordinary server commands."""
import unittest

from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_operations import Operation
from tests.test_rts_combat018 import add


class TacticalOrderTests(unittest.TestCase):
    def test_stop_cancels_movement_and_fire_until_another_order(self):
        op = Operation(ruleset=4)
        unit = add(op, 'human', 'scout', (5, 5))
        target = add(op, 'android', 'scout', (6, 5))
        op.command('human', unit, 'attack', target)
        op.command('human', unit, 'stop', None)
        for _ in range(4):
            op.step()
        self.assertEqual(op.entities[unit].order, ('stop', None))
        self.assertEqual(op.entities[unit].pos, (5, 5))
        self.assertEqual(op.entities[target].hp, 60)
        op.command('human', unit, 'move', (5, 6))
        op.step()
        self.assertEqual(op.entities[unit].pos, (5, 6))
        self.assertIsNone(op.entities[unit].order)

    def test_hold_fires_in_range_but_never_pursues(self):
        op = Operation(ruleset=4)
        unit = add(op, 'human', 'scout', (5, 5))
        target = add(op, 'android', 'scout', (7, 5))
        op.command('human', unit, 'hold', None)
        op.step()
        self.assertEqual(op.entities[target].hp, 46)
        op.entities[target].pos = (8, 5)
        for _ in range(4):
            op.step()
        self.assertEqual(op.entities[unit].pos, (5, 5))
        self.assertEqual(op.entities[unit].order, ('hold', (5, 5)))
        self.assertEqual(op.entities[target].hp, 46)

    def test_reissuing_hold_does_not_reset_weapon_cooldown(self):
        op = Operation(ruleset=4)
        unit = add(op, 'human', 'scout', (5, 5))
        target = add(op, 'android', 'scout', (6, 5))
        op.command('human', unit, 'hold', None)
        op.step()
        self.assertEqual(op.entities[unit].ready, 3)
        op.command('human', unit, 'hold', None)
        op.step()
        self.assertEqual(op.entities[target].hp, 46)
        op.step()
        self.assertEqual(op.entities[target].hp, 32)

    def test_auto_target_choice_uses_geometry_not_ids(self):
        for nearest_id, other_id in (('z-nearest', 'a-other'), ('a-nearest', 'z-other')):
            with self.subTest(nearest_id=nearest_id):
                op = Operation(ruleset=4)
                unit = add(op, 'human', 'rover', (5, 5))
                nearest = add(op, 'android', 'scout', (6, 5), uid=nearest_id)
                other = add(op, 'android', 'scout', (7, 5), uid=other_id)
                op.command('human', unit, 'hold', None)
                op.step()
                self.assertEqual(op.entities[nearest].hp, 47)
                self.assertEqual(op.entities[other].hp, 60)

    def test_attack_move_fights_then_resumes_original_destination_and_holds(self):
        op = Operation(ruleset=4)
        unit = add(op, 'human', 'scout', (5, 5))
        target = add(op, 'android', 'scout', (6, 5), hp=14)
        goal = (9, 5)
        op.command('human', unit, 'attack_move', goal)
        op.step()
        self.assertNotIn(target, op.entities)
        self.assertEqual(op.entities[unit].pos, (5, 5))
        self.assertEqual(op.entities[unit].order, ('attack_move', goal))
        op.step()
        self.assertEqual(op.entities[unit].pos, (5, 5))
        for _ in range(4):
            op.step()
        self.assertEqual(op.entities[unit].pos, goal)
        self.assertEqual(op.entities[unit].order, ('hold', goal))

    def test_attack_move_does_not_chase_a_departing_target(self):
        op = Operation(ruleset=4)
        unit = add(op, 'human', 'scout', (5, 5))
        target = add(op, 'android', 'scout', (6, 5))
        op.command('human', unit, 'attack_move', (9, 5))
        op.step()
        op.entities[target].pos = (18, 18)
        op.step()
        op.step()
        self.assertEqual(op.entities[unit].pos, (6, 5))
        self.assertEqual(op.entities[unit].order, ('attack_move', (9, 5)))
        self.assertEqual(op.entities[target].hp, 46)

    def test_attack_move_does_not_detour_towards_visible_out_of_range_enemy(self):
        op = Operation(ruleset=4)
        unit = add(op, 'human', 'scout', (6, 8))
        target = add(op, 'android', 'scout', (3, 8))
        self.assertIn(target, op.visible('human'))
        op.command('human', unit, 'attack_move', (9, 8))
        op.step()
        self.assertEqual(op.entities[unit].pos, (7, 8))
        self.assertEqual(op.entities[target].hp, 60)

    def test_attack_move_at_destination_becomes_hold_even_when_it_fires(self):
        op = Operation(ruleset=4)
        unit = add(op, 'human', 'scout', (5, 5))
        target = add(op, 'android', 'scout', (6, 5))
        op.command('human', unit, 'attack_move', (5, 5))
        op.step()
        self.assertEqual(op.entities[unit].order, ('hold', (5, 5)))
        self.assertEqual(op.entities[target].hp, 46)

    def test_stationary_orders_interrupt_cargo_job_without_losing_cargo(self):
        for command in ('stop', 'hold'):
            with self.subTest(command=command):
                op = Operation(ruleset=4)
                refinery = add(op, 'human', 'refinery', (2, 1))
                uid = add(op, 'human', 'harvester', (3, 1))
                unit = op.entities[uid]
                unit.cargo = 5
                unit.harvest_target = (3, 3)
                unit.delivery_target = refinery
                unit.unload_remaining = 1
                unit.cargo_state = 'unloading'
                unit.order = ('return', refinery)
                op.logistics_totals['human']['extracted'] = 5
                op.deposits[(3, 3)] -= 5
                op.command('human', uid, command, None)
                for _ in range(3):
                    op.step()
                self.assertEqual(unit.cargo, 5)
                self.assertEqual(unit.cargo_state, 'idle')
                self.assertIsNone(unit.harvest_target)
                self.assertIsNone(unit.delivery_target)
                self.assertEqual(unit.unload_remaining, 0)
                self.assertEqual(op.credits['human'], 260)
                op.command('human', uid, 'return', refinery)
                op.step()
                self.assertEqual(unit.cargo, 5)
                op.step()
                self.assertEqual(unit.cargo, 0)
                self.assertEqual(op.credits['human'], 265)
                self.assertIsNone(unit.order)

    def test_invalid_tactical_commands_leave_every_field_unchanged(self):
        op = Operation(ruleset=4, blocked=((8, 8),))
        armed = add(op, 'human', 'scout', (5, 5))
        miner = add(op, 'human', 'harvester', (3, 2))
        op.command('human', miner, 'harvest', (3, 3))
        op.step()
        invalid = [('stop', armed, (5, 5)), ('hold', armed, 'enemy'),
                   ('attack_move', miner, (7, 5)), ('attack_move', armed, (8, 8)),
                   ('attack_move', armed, (-1, 0)), ('attack_move', armed, (True, 5)),
                   ('attack_move', armed, None)]
        for command, unit, target in invalid:
            with self.subTest(command=command, target=target):
                before = encode(op)
                with self.assertRaises(ValueError):
                    op.command('human', unit, command, target)
                self.assertEqual(encode(op), before)

    def test_legacy_versions_reject_new_orders_without_changing_projection(self):
        for version in (1, 2, 3):
            with self.subTest(version=version):
                op = Operation(ruleset=version)
                uid = add(op, 'human', 'scout', (5, 5))
                for command, target in (('stop', None), ('hold', None), ('attack_move', (7, 5))):
                    before = encode(op)
                    with self.assertRaises(ValueError):
                        op.command('human', uid, command, target)
                    self.assertEqual(encode(op), before)
                self.assertNotIn('tactical_commands', op.catalogue('human'))
                self.assertTrue(all('order' not in e for e in op.view('human')['entities']))

    def test_tactical_catalogue_and_own_order_are_defensive_and_private(self):
        op = Operation(ruleset=4)
        mine = add(op, 'human', 'scout', (5, 5))
        other = add(op, 'android', 'scout', (6, 5))
        op.command('human', mine, 'attack_move', (9, 5))
        op.command('android', other, 'stop', None)
        view = op.view('human')
        own = next(e for e in view['entities'] if e['id'] == mine)
        enemy = next(e for e in view['entities'] if e['id'] == other)
        self.assertEqual(own['order'], {'kind': 'attack_move', 'target': (9, 5)})
        self.assertNotIn('order', enemy)
        catalogue = view['catalogue']['tactical_commands']
        self.assertEqual([entry['id'] for entry in catalogue], ['stop', 'hold', 'attack_move'])
        self.assertFalse(catalogue[0]['armed_only'])
        self.assertTrue(catalogue[2]['armed_only'])
        own['order']['kind'] = 'stop'
        catalogue[0]['name'] = 'changed locally'
        self.assertEqual(op.entities[mine].order, ('attack_move', (9, 5)))
        self.assertEqual(op.catalogue('human')['tactical_commands'][0]['name'], 'Стоп')


if __name__ == '__main__':
    unittest.main()
