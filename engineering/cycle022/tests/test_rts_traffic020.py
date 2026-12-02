"""Ruleset-6 traffic acceptance and published-v5 trajectory regression."""
import hashlib
import json
import unittest

from pulsarark_lab import battle_state, planetary_movement as movement
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.planetary_tactics import visible_distances


class Traffic020Tests(unittest.TestCase):
    def unit(self, op, position, goal=None, side='human', kind='harvester'):
        uid = op._add(side, kind, position)
        if goal is not None:
            op.command(side, uid, 'move', goal)
        return op.entities[uid]

    def assert_geometry(self, op):
        from pulsarark_lab.planetary_spatial import cells
        occupied = set()
        for unit in op.entities.values():
            footprint = set(cells(op, unit))
            self.assertFalse(footprint & occupied)
            self.assertFalse(footprint & op.blocked)
            self.assertTrue(all(op._inside(cell) for cell in footprint))
            occupied.update(footprint)

    def test_following_pair_moves_together_regardless_of_id_order_or_side(self):
        for side in ('human', 'android'):
            for reverse in (False, True):
                with self.subTest(side=side, reverse=reverse):
                    op = Operation(ruleset=6)
                    rows = [('rear', (5, 8), (6, 8)), ('front', (6, 8), (7, 8))]
                    units = {label: self.unit(op, position, goal, side)
                             for label, position, goal in (reversed(rows) if reverse else rows)}
                    op.step()
                    self.assertEqual(units['rear'].pos, (6, 8))
                    self.assertEqual(units['front'].pos, (7, 8))
                    self.assertTrue(all(unit.order is None for unit in units.values()))
                    self.assertFalse(op.traffic_wait)
                    self.assert_geometry(op)

    def test_three_car_chain_uses_snapshot_and_one_cell_per_tick(self):
        op = Operation(ruleset=6)
        units = [self.unit(op, (x, 8), (x + 1, 8)) for x in (5, 6, 7)]
        op.step()
        self.assertEqual([unit.pos for unit in units], [(6, 8), (7, 8), (8, 8)])
        self.assert_geometry(op)

    def test_contested_cell_ignores_ids_insertion_order_and_side_spelling(self):
        outcomes = []
        for reverse in (False, True):
            for swap_sides in (False, True):
                op = Operation(ruleset=6)
                rows = [('left', (5, 8), 'android' if swap_sides else 'human'),
                        ('right', (7, 8), 'human' if swap_sides else 'android')]
                units = {label: self.unit(op, position, (6, 8), side)
                         for label, position, side in (reversed(rows) if reverse else rows)}
                op.step()
                outcomes.append(tuple(sorted((label, unit.pos) for label, unit in units.items())))
                self.assertEqual(sum(unit.pos == (6, 8) for unit in units.values()), 1)
                self.assertEqual(sorted(op.traffic_wait.values()), [1])
                self.assert_geometry(op)
        self.assertEqual(len(set(outcomes)), 1)

    def test_an_older_wait_wins_over_the_current_geometry_tie_break(self):
        for older_position, younger_position in (((5, 8), (7, 8)), ((7, 8), (5, 8))):
            op = Operation(ruleset=6)
            older = self.unit(op, older_position, (6, 8))
            younger = self.unit(op, younger_position, (6, 8))
            op.tick = 3
            op.traffic_wait[older.id] = 3
            op.step()
            self.assertEqual(older.pos, (6, 8))
            self.assertEqual(younger.pos, younger_position)
            self.assertNotIn(older.id, op.traffic_wait)
            self.assertEqual(op.traffic_wait[younger.id], 1)

    def test_coordinate_tie_break_rotates_between_ticks(self):
        winners = set()
        for tick in range(4):
            op = Operation(ruleset=6)
            left = self.unit(op, (5, 8), (6, 8))
            right = self.unit(op, (7, 8), (6, 8))
            op.tick = tick
            op.step()
            winners.add('left' if left.pos == (6, 8) else 'right')
        self.assertEqual(winners, {'left', 'right'})

    def test_wait_age_is_bounded_and_stops_do_not_get_wait_priority(self):
        op = Operation(ruleset=6)
        waiting = self.unit(op, (5, 8), (6, 8))
        parked = self.unit(op, (6, 8))
        op.command('human', parked.id, 'hold', None)
        op.tick = 300
        op.traffic_wait[waiting.id] = 254
        for _ in range(3):
            op.step()
        self.assertEqual(op.traffic_wait, {waiting.id: 255})
        self.assertEqual(parked.pos, (6, 8))
        self.assertEqual(waiting.pos, (5, 8))

    def test_friendly_head_on_uses_real_side_cell_and_keeps_destination(self):
        op = Operation(ruleset=6)
        left = self.unit(op, (5, 8), (6, 8))
        right = self.unit(op, (6, 8), (5, 8))
        previous = {left.id: left.pos, right.id: right.pos}
        moved_sideways = False
        for _ in range(5):
            op.step()
            for unit in (left, right):
                self.assertLessEqual(op._distance(previous[unit.id], unit.pos), 1)
                moved_sideways |= unit.pos[1] != 8
            self.assertFalse(left.pos == previous[right.id] and right.pos == previous[left.id])
            self.assert_geometry(op)
            previous = {left.id: left.pos, right.id: right.pos}
        self.assertTrue(moved_sideways)
        self.assertEqual((left.pos, right.pos), ((6, 8), (5, 8)))
        self.assertIsNone(left.order)
        self.assertIsNone(right.order)

    def test_opposing_friends_in_narrow_corridor_wait_without_swap(self):
        op = Operation(ruleset=6, blocked=((5, 7), (5, 9), (6, 7), (6, 9)))
        left = self.unit(op, (5, 8), (6, 8))
        right = self.unit(op, (6, 8), (5, 8))
        for _ in range(4):
            op.step()
            self.assertEqual((left.pos, right.pos), ((5, 8), (6, 8)))
            self.assert_geometry(op)
        self.assertEqual(op.traffic_wait, {left.id: 4, right.id: 4})

    def test_hostile_exchange_and_hostile_vacating_follow_are_not_allowed(self):
        for enemy_goal in ((5, 8), (7, 8)):
            op = Operation(ruleset=6)
            human = self.unit(op, (5, 8), (6, 8))
            enemy = self.unit(op, (6, 8), enemy_goal, side='android')
            op.step()
            self.assertEqual(human.pos, (5, 8))
            self.assertEqual(enemy.pos, (6, 8) if enemy_goal == (5, 8) else (7, 8))
            self.assert_geometry(op)

    def test_stationary_orders_and_idle_friends_are_never_displaced(self):
        for order in (None, 'hold', 'stop'):
            op = Operation(ruleset=6)
            moving = self.unit(op, (5, 8), (6, 8))
            parked = self.unit(op, (6, 8))
            if order:
                op.command('human', parked.id, order, None)
            op.step()
            self.assertEqual((moving.pos, parked.pos), ((5, 8), (6, 8)))
            self.assertNotIn(parked.id, op.traffic_wait)
            self.assertNotIn(parked.pos, visible_distances(op, moving, op.visible('human')))

    def test_return_arrival_cannot_also_unload_in_same_tick(self):
        op = Operation(ruleset=6)
        refinery = op.entities[op._add('human', 'refinery', (5, 5))]
        refinery.ready = 0
        unit = self.unit(op, (3, 5))
        unit.cargo = 7
        source = next(iter(op.deposits))
        op.deposits[source] -= 7
        op.logistics_totals['human']['extracted'] = 7
        op.command('human', unit.id, 'return', refinery.id)
        credits = op.credits['human']
        op.step()
        self.assertEqual(unit.pos, (4, 5))
        self.assertEqual(unit.cargo, 7)
        self.assertEqual(unit.unload_remaining, 0)
        self.assertEqual(op.credits['human'], credits)
        op.step()
        self.assertEqual(unit.unload_remaining, 1)
        op.step()
        self.assertEqual(unit.cargo, 0)
        self.assertEqual(op.credits['human'], credits + 7)
        self.assertFalse(op.traffic_wait)

    def test_returner_without_a_ready_receiver_is_solid_for_route_planning(self):
        for receiver_state in ('destroyed', 'unfinished'):
            with self.subTest(receiver=receiver_state):
                op = Operation(ruleset=6)
                refinery = op.entities[op._add('human', 'refinery', (9, 6))]
                refinery.ready = 0
                carrier = self.unit(op, (6, 8))
                carrier.cargo = 7
                op.deposits[next(iter(op.deposits))] -= 7
                op.logistics_totals['human']['extracted'] = 7
                op.command('human', carrier.id, 'return', refinery.id)
                if receiver_state == 'destroyed':
                    del op.entities[refinery.id]
                else:
                    refinery.ready = 100
                traveler = self.unit(op, (5, 8), (8, 8))
                for _ in range(6):
                    op.step()
                    self.assert_geometry(op)
                    self.assertEqual(carrier.pos, (6, 8))
                    self.assertEqual(carrier.cargo, 7)
                self.assertEqual(traveler.pos, (8, 8))
                self.assertEqual(carrier.cargo_state, 'waiting_refinery')

    def test_no_intent_friend_with_move_into_hq_is_replanned_as_stationary(self):
        op = Operation(ruleset=6)
        front = self.unit(op, (6, 8), (1, 1))
        traveler = self.unit(op, (5, 8), (8, 8))
        previous = traveler.pos
        for _ in range(6):
            op.step()
            self.assert_geometry(op)
            self.assertEqual(front.pos, (6, 8))
            self.assertLessEqual(op._distance(previous, traveler.pos), 1)
            previous = traveler.pos
        self.assertEqual(traveler.pos, (8, 8))
        self.assertEqual(front.order, ('move', (1, 1)))
        self.assertEqual(op.traffic_wait, {front.id: 6})

    def test_cascading_no_intents_are_replanned_before_physical_commit(self):
        op = Operation(ruleset=6)
        first = self.unit(op, (5, 6), (1, 1))
        second = self.unit(op, (5, 7), (5, 6))
        traveler = self.unit(op, (5, 8), (8, 6))
        op.step()
        self.assertNotEqual(traveler.pos, (5, 8))
        for _ in range(6):
            op.step()
            self.assert_geometry(op)
        self.assertEqual((first.pos, second.pos), ((5, 6), (5, 7)))
        self.assertEqual(traveler.pos, (8, 6))
        self.assertEqual(op.traffic_wait, {first.id: 7, second.id: 7})

    def test_returner_uses_another_service_edge_when_a_friend_cannot_vacate(self):
        op = Operation(ruleset=6)
        refinery = op.entities[op._add('human', 'refinery', (5, 5))]
        refinery.ready = 0
        stalled = self.unit(op, (4, 5), (1, 1))
        carrier = self.unit(op, (3, 5))
        carrier.cargo = 7
        op.deposits[next(iter(op.deposits))] -= 7
        op.logistics_totals['human']['extracted'] = 7
        op.command('human', carrier.id, 'return', refinery.id)
        credits = op.credits['human']
        for _ in range(5):
            op.step()
            self.assert_geometry(op)
            self.assertEqual(stalled.pos, (4, 5))
        self.assertNotEqual(carrier.pos, stalled.pos)
        self.assertEqual(carrier.cargo, 0)
        self.assertEqual(op.logistics_totals['human']['delivered'], 7)
        self.assertEqual(op.credits['human'], credits + 7)

    def test_harvest_convoy_moves_before_mining_and_never_combines_actions(self):
        op = Operation(ruleset=6)
        op.deposits[(8, 8)] = 30
        rear = self.unit(op, (5, 8))
        front = self.unit(op, (6, 8))
        for unit in (rear, front):
            op.command('human', unit.id, 'harvest', (8, 8))
        op.step()
        self.assertEqual((rear.pos, front.pos), ((6, 8), (7, 8)))
        self.assertEqual((rear.cargo, front.cargo), (0, 0))
        op.step()
        self.assertEqual(front.pos, (7, 8))
        self.assertEqual(front.cargo, 5)
        self.assertEqual(op.logistics_totals['human']['extracted'], 5)
        self.assertNotIn(front.id, op.traffic_wait)

    def test_unit_that_fired_stays_solid_for_a_follower(self):
        op = Operation(ruleset=6)
        follower = self.unit(op, (5, 8), (6, 8))
        shooter = self.unit(op, (6, 8), kind='scout')
        enemy = self.unit(op, (8, 8), side='android')
        op.command('human', shooter.id, 'attack_move', (6, 12))
        hp = enemy.hp
        op.step()
        self.assertLess(enemy.hp, hp)
        self.assertEqual((follower.pos, shooter.pos), ((5, 8), (6, 8)))
        self.assertGreater(shooter.ready, op.tick)
        self.assertNotIn(shooter.id, op.traffic_wait)

    def test_cell_vacated_by_combat_death_is_available_before_movement(self):
        op = Operation(ruleset=6)
        follower = self.unit(op, (5, 8), (6, 8))
        shooter = self.unit(op, (4, 8), kind='scout')
        enemy = self.unit(op, (6, 8), side='android')
        enemy.hp = 1
        op.command('human', shooter.id, 'attack', enemy.id)
        op.step()
        self.assertNotIn(enemy.id, op.entities)
        self.assertEqual(follower.pos, (6, 8))
        self.assert_geometry(op)

    def test_unseen_distant_occupancy_does_not_change_first_known_step(self):
        results = []
        for hidden in (False, True):
            op = Operation(ruleset=6)
            moving = self.unit(op, (3, 8), (20, 8))
            if hidden:
                enemy = self.unit(op, (15, 8), side='android')
                self.assertNotIn(enemy.id, op.visible('human'))
            op.step()
            results.append((moving.pos, movement.view(op, moving)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][0], (4, 8))

    def test_wait_projection_is_owner_only_and_has_no_blocker_identity(self):
        op = Operation(ruleset=6)
        moving = self.unit(op, (5, 8), (6, 8))
        enemy = self.unit(op, (6, 8), side='android')
        op.step()
        own = {entity['id']: entity for entity in op.view('human')['entities']}
        other = {entity['id']: entity for entity in op.view('android')['entities']}
        self.assertEqual(own[moving.id]['traffic'], {'waiting_ticks': 1, 'waiting': True})
        self.assertNotIn('traffic', own[enemy.id])
        self.assertNotIn('traffic', other[moving.id])

    def test_checkpoint_preserves_wait_then_exact_following_after_resume(self):
        op = Operation(ruleset=6)
        moving = self.unit(op, (5, 8), (6, 8))
        parked = self.unit(op, (6, 8))
        op.command('human', parked.id, 'hold', None)
        op.step()
        saved = battle_state.encode(op)
        restored = battle_state.decode(saved)
        self.assertEqual(saved, battle_state.encode(restored))
        self.assertEqual(restored.traffic_wait, {moving.id: 1})
        for candidate in (op, restored):
            candidate.command('human', parked.id, 'move', (7, 8))
            candidate.step()
            self.assertFalse(hasattr(candidate, '_traffic_phase'))
        self.assertEqual(battle_state.encode(op), battle_state.encode(restored))
        self.assertEqual(op.entities[moving.id].pos, (6, 8))

    def test_wait_validator_rejects_bad_ages_dead_ids_and_stationary_entries(self):
        op = Operation(ruleset=6)
        moving = self.unit(op, (5, 8), (6, 8))
        parked = self.unit(op, (6, 8))
        op.tick = 5
        valid = {moving.id: 2}
        self.assertEqual(movement.validate_saved(op, valid), valid)
        invalid = (None, [], {moving.id: True}, {moving.id: 0}, {moving.id: -1},
                   {moving.id: 6}, {moving.id: 256}, {'missing': 1}, {parked.id: 1},
                   {next(uid for uid, entity in op.entities.items() if entity.kind == 'hq'): 1})
        original = battle_state.encode(op)
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(ValueError):
                movement.validate_saved(op, data)
        self.assertEqual(battle_state.encode(op), original)

    def test_valid_new_order_clears_age_but_rejected_order_does_not(self):
        op = Operation(ruleset=6)
        moving = self.unit(op, (5, 8), (6, 8))
        self.unit(op, (6, 8))
        op.step()
        with self.assertRaises(ValueError):
            op.command('human', moving.id, 'move', (-1, 8))
        self.assertEqual(op.traffic_wait[moving.id], 1)
        op.command('human', moving.id, 'hold', None)
        self.assertNotIn(moving.id, op.traffic_wait)

    def test_attack_move_arrival_becomes_hold_after_movement_commit(self):
        op = Operation(ruleset=6)
        unit = self.unit(op, (5, 8), kind='scout')
        op.command('human', unit.id, 'attack_move', (6, 8))
        op.step()
        self.assertEqual(unit.pos, (6, 8))
        self.assertEqual(unit.order, ('hold', (6, 8)))
        self.assertFalse(op.traffic_wait)

    def test_published_v5_checkpoint_and_both_views_retain_exact_trajectory(self):
        from pulsarark_lab.planetary_autopilot import apply_side
        op = Operation(ruleset=5)
        states = []
        for _ in range(31):
            states.append((battle_state.encode(op), op.view('human'), op.view('android')))
            if op.winner:
                break
            for side in ('human', 'android'):
                apply_side(op, side, 'auto', 16)
            op.step()
        raw = json.dumps(states, sort_keys=True, separators=(',', ':')).encode()
        self.assertEqual(len(states), 31)
        self.assertEqual(len(raw), 430252)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), '0efd72934cbf26afcc25c03bd1a44d985665aedf23666760cb71cf97cb5ce9ee')


if __name__ == '__main__':
    unittest.main()
