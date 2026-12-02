"""Footprints, authoritative exits and future-only factory rally policies."""
from copy import deepcopy
import hashlib
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pulsarark_lab import planetary_spatial as spatial, rts_rules
from pulsarark_lab.battle_state import encode, decode
from pulsarark_lab.planetary_autopilot import apply
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.planetary_tactics import visible_distances
from pulsarark_lab.planetary_terrain import operation_for


def add(op, kind, pos, side='human', ready=0):
    uid = op._add(side, kind, pos)
    op.entities[uid].ready = ready
    return op.entities[uid]


def base():
    """Preplaced geometry fixture; train commands below still pay normal prices."""
    op = Operation(ruleset=5)
    add(op, 'generator', (0, 1))
    add(op, 'refinery', (3, 0))
    factory = add(op, 'factory', (4, 2))
    return op, factory


class FootprintTests(unittest.TestCase):
    def test_opt_in_sizes_and_mirrored_hq_margins(self):
        op = Operation(ruleset=5)
        self.assertEqual(rts_rules.validate_version(5), 5)
        self.assertEqual(spatial.dimensions(op, 'hq'), (2, 2))
        self.assertEqual(spatial.dimensions(op, 'refinery'), (2, 2))
        self.assertEqual(spatial.dimensions(op, 'factory'), (3, 2))
        self.assertEqual(spatial.dimensions(op, 'generator'), (1, 1))
        self.assertEqual(spatial.dimensions(op, 'warden'), (1, 1))
        hqs = {e.side: e for e in op.entities.values()}
        self.assertEqual(set(spatial.cells(op, hqs['android'])),
                         {(23-x, 23-y) for x, y in spatial.cells(op, hqs['human'])})
        for pos in spatial.cells(op, hqs['human']):
            self.assertFalse(op._free(pos))

    def test_starting_non_anchor_cells_cannot_overlap_terrain(self):
        with self.assertRaises(ValueError):
            Operation(ruleset=5, blocked=((2, 2),))
        # The same cell was ordinary ground under each published ruleset.
        for version in (1, 2, 3, 4):
            self.assertEqual(Operation(ruleset=version, blocked=((2, 2),)).ruleset, version)

    def test_invalid_footprint_is_rejected_before_any_purchase_or_serial_change(self):
        op, _ = base()
        op.blocked = frozenset({(8, 4)})
        add(op, 'generator', (10, 10))
        for kind, pos in [('generator', (2, 2)), ('refinery', (3, 2)),
                          ('factory', (22, 1)), ('refinery', (7, 3)),
                          ('factory', (10, 11))]:
            with self.subTest(kind=kind, pos=pos):
                before = deepcopy(op.__dict__)
                with self.assertRaises(ValueError):
                    op.build('human', kind, pos)
                self.assertEqual(op.__dict__, before)

    def test_build_radius_uses_nearest_cells_and_unfinished_buildings_block(self):
        op = Operation(ruleset=5)
        uid = op.build('human', 'generator', (4, 2))
        self.assertFalse(op._free((4, 2)))
        self.assertGreater(op.entities[uid].ready, op.tick)
        with self.assertRaises(ValueError):
            op.build('human', 'generator', (5, 2))
        op.step(); op.step()
        other = op.build('human', 'generator', (5, 2))
        self.assertEqual(op.entities[other].pos, (5, 2))

    def test_all_cells_of_unfinished_factory_block_path_queries_and_motion(self):
        op, factory = base()
        factory.ready = 100
        unit = add(op, 'scout', (3, 2))
        blocked = set(spatial.cells(op, factory))
        distances = visible_distances(op, unit, op.visible('human'))
        self.assertFalse(blocked.intersection(distances))
        self.assertFalse(blocked.intersection(visible_distances(op, unit, frozenset())))
        op.command('human', unit.id, 'move', (7, 2))
        visited = []
        for _ in range(12):
            op.step(); visited.append(unit.pos)
            if unit.pos == (7, 2): break
        self.assertEqual(unit.pos, (7, 2))
        self.assertFalse(blocked.intersection(visited))

    def test_perimeter_has_cardinal_cells_without_corner_spawning(self):
        op, factory = base()
        perimeter = spatial.perimeter(op, factory)
        self.assertEqual(len(perimeter), 10)
        self.assertTrue(all(spatial.distance(op, p, factory) == 1 for p in perimeter))
        self.assertFalse(set(perimeter).intersection(spatial.cells(op, factory)))
        self.assertNotIn((3, 1), perimeter)
        self.assertNotIn((7, 4), perimeter)

    def test_build_cannot_seal_last_static_exit_of_existing_factory(self):
        op = Operation(ruleset=5)
        factory = add(op, 'factory', (8, 8))
        exit_cell = (8, 7)
        op.blocked = frozenset(set(spatial.perimeter(op, factory)) - {exit_cell})
        before = deepcopy(op.__dict__)
        self.assertFalse(spatial.buildable(op, 'human', 'generator', exit_cell))
        with self.assertRaises(ValueError):
            op.build('human', 'generator', exit_cell)
        self.assertEqual(op.__dict__, before)

    def test_new_service_building_requires_static_exit(self):
        op = Operation(ruleset=5)
        add(op, 'generator', (5, 5))
        add(op, 'refinery', (6, 6))
        candidate = SimpleNamespace(kind='factory', pos=(8, 8))
        op.blocked = frozenset(spatial.perimeter(op, candidate))
        self.assertFalse(spatial.buildable(op, 'human', 'factory', candidate.pos))
        with self.assertRaises(ValueError):
            op.build('human', 'factory', candidate.pos)

    def test_known_build_check_and_paths_do_not_use_hidden_footprints(self):
        op = Operation(ruleset=5)
        unit = add(op, 'scout', (0, 8))
        enemy = add(op, 'factory', (9, 8), side='android')
        self.assertNotIn(enemy.id, op.visible('human'))
        self.assertNotIn((9, 8), spatial.known_occupied(op, 'human'))
        distances = visible_distances(op, unit, op.visible('human'))
        self.assertIn((10, 8), distances)
        op._move_toward(unit, (15, 8))
        self.assertEqual(unit.pos, (1, 8))
        # Even if a future sensor model hides an immediately adjacent cell,
        # a permitted planned step never overlaps its authoritative contents.
        unit.pos = (8, 8)
        visible = op.visible
        with patch.object(op, 'visible', side_effect=lambda side: visible(side) - {enemy.id}):
            op._move_toward(unit, (15, 8))
        self.assertEqual(unit.pos, (8, 8))

    def test_known_placement_does_not_reveal_unobserved_entities(self):
        op, _ = base()
        enemy = add(op, 'scout', (6, 5), side='android')
        visible = op.visible
        with patch.object(op, 'visible', side_effect=lambda side: visible(side) - {enemy.id}):
            self.assertTrue(spatial.buildable(op, 'human', 'generator', enemy.pos, known=True))
            self.assertFalse(spatial.buildable(op, 'human', 'generator', enemy.pos))


class ProductionAndRallyTests(unittest.TestCase):
    def test_rally_waits_for_connected_exit_instead_of_spawning_in_a_pocket(self):
        op = Operation(ruleset=5)
        for kind, pos, ticks in [('generator', (0, 1), 2), ('refinery', (0, 3), 3),
                                 ('factory', (3, 0), 4)]:
            uid = op.build('human', kind, pos)
            for _ in range(ticks): op.step()
        factory = op.entities[uid]
        # (2,0) is open ground, but trapped by HQ, generator and factory.
        self.assertIn((2, 0), spatial.factory_exit_cells(op, factory))
        op.command('human', factory.id, 'rally', (6, 3))
        self.assertNotIn((2, 0), spatial.factory_exit_cells(op, factory))
        blockers = {p: add(op, 'harvester', p) for p in spatial.factory_exit_cells(op, factory)}
        op.train('human', factory.id, 'scout')
        for _ in range(4): op.step()
        self.assertEqual(op.queues[factory.id], [['scout', 0]])
        self.assertFalse(any(e.kind == 'scout' for e in op.entities.values()))
        public = next(e for e in op.view('human')['entities'] if e['id'] == factory.id)
        self.assertTrue(public['production_state']['blocked_exit'])
        self.assertEqual(public['production_state']['exit_cells'], [])
        op.command('human', blockers[(6, 1)].id, 'move', (7, 1))
        op.step()  # Production precedes movement: still no free connected exit.
        self.assertEqual(op.queues[factory.id], [['scout', 0]])
        op.step()
        scout = next(e for e in op.entities.values() if e.kind == 'scout')
        self.assertEqual(scout.pos, (6, 1))
        for _ in range(3): op.step()
        self.assertEqual((scout.pos, scout.order), ((6, 3), ('hold', (6, 3))))
        self.assertEqual(sum(e.kind == 'scout' for e in op.entities.values()), 1)

    def test_later_building_on_rally_pauses_paid_queue_through_restore_until_clear(self):
        op, factory = base()
        op.command('human', factory.id, 'rally', (8, 3))
        op.train('human', factory.id, 'scout')
        op.build('human', 'generator', (8, 3))
        for _ in range(3): op.step()
        self.assertEqual(op.queues[factory.id], [['scout', 0]])
        self.assertEqual(spatial.factory_exit_cells(op, factory), ())
        saved = encode(op); op = decode(saved)
        self.assertEqual(encode(op), saved)
        self.assertEqual(op.rally_points[factory.id], (8, 3))
        credits = op.credits['human']
        op.command('human', factory.id, 'rally', None)
        op.step()
        scout = next(e for e in op.entities.values() if e.kind == 'scout')
        self.assertIsNone(scout.order)
        self.assertEqual(op.queues[factory.id], [])
        self.assertEqual(op.credits['human'], credits)

    def test_mobile_traffic_beyond_exit_does_not_erase_static_rally_route(self):
        op, factory = base()
        for y in range(op.size): add(op, 'harvester', (9, y))
        op.command('human', factory.id, 'rally', (12, 3))
        self.assertTrue(spatial.factory_exit_cells(op, factory))
        op.train('human', factory.id, 'scout')
        op.step(); op.step()
        scout = next(e for e in op.entities.values() if e.kind == 'scout')
        self.assertEqual(scout.order, ('attack_move', (12, 3)))
        self.assertEqual(op.queues[factory.id], [])

    def test_mobile_exit_blockers_wait_without_refund_or_duplicate_birth(self):
        op = Operation(ruleset=5)
        add(op, 'generator', (5, 5))
        add(op, 'refinery', (6, 6))
        candidate = SimpleNamespace(kind='factory', pos=(8, 8))
        blockers = [add(op, 'harvester', p) for p in spatial.perimeter(op, candidate)]
        # Units can move away later; they do not make this construction illegal.
        uid = op.build('human', 'factory', candidate.pos)
        for _ in range(4): op.step()
        op.train('human', uid, 'scout')
        paid_balance = op.credits['human']
        for _ in range(5): op.step()
        self.assertEqual(op.queues[uid], [['scout', 0]])
        self.assertFalse(any(e.kind == 'scout' for e in op.entities.values()))
        factory_view = next(e for e in op.view('human')['entities'] if e['id'] == uid)
        self.assertTrue(factory_view['production_state']['blocked_exit'])
        self.assertEqual(op.credits['human'], paid_balance)
        opened = blockers[0].pos
        del op.entities[blockers[0].id]
        op.step()
        units = [e for e in op.entities.values() if e.kind == 'scout']
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0].pos, opened)
        self.assertEqual(units[0].ready, op.tick + 1)
        self.assertEqual(op.queues[uid], [])
        for _ in range(3): op.step()
        self.assertEqual(sum(e.kind == 'scout' for e in op.entities.values()), 1)
        self.assertEqual(op.credits['human'], paid_balance)

    def test_rally_applies_only_to_future_units_and_clear_keeps_existing_orders(self):
        op, factory = base()
        first, second = (9, 5), (10, 6)
        op.command('human', factory.id, 'rally', first)
        op.train('human', factory.id, 'scout')
        op.step(); op.step()
        scout = next(e for e in op.entities.values() if e.kind == 'scout')
        self.assertEqual(scout.order, ('attack_move', first))
        self.assertIn(scout.pos, spatial.perimeter(op, factory))
        self.assertGreater(scout.ready, op.tick)
        op.command('human', factory.id, 'rally', second)
        self.assertEqual(scout.order, ('attack_move', first))
        op.train('human', factory.id, 'harvester')
        op.step(); op.step()
        miner = next(e for e in op.entities.values() if e.kind == 'harvester')
        self.assertEqual(miner.order, ('move', second))
        self.assertEqual(miner.cargo, 0)
        op.command('human', factory.id, 'rally', None)
        self.assertNotIn(factory.id, op.rally_points)
        self.assertEqual(miner.order, ('move', second))
        op.train('human', factory.id, 'rover')
        for _ in range(3): op.step()
        rover = next(e for e in op.entities.values() if e.kind == 'rover')
        self.assertIsNone(rover.order)

    def test_invalid_rally_has_no_side_effects_and_requires_completed_own_factory(self):
        op, factory = base()
        unit = add(op, 'scout', (7, 6))
        enemy = add(op, 'factory', (14, 8), side='android')
        op.command('human', factory.id, 'rally', (10, 6))
        invalid = [(factory.id, 'enemy'), (factory.id, (True, 4)),
                   (factory.id, (-1, 0)), (factory.id, (5, 3)),
                   (factory.id, unit.pos), (unit.id, (10, 7)),
                   (enemy.id, (10, 7))]
        for uid, target in invalid:
            before = deepcopy(op.__dict__)
            with self.assertRaises(ValueError):
                op.command('human', uid, 'rally', target)
            self.assertEqual(op.__dict__, before)
        factory.ready = op.tick + 5
        before = deepcopy(op.__dict__)
        with self.assertRaises(ValueError): op.command('human', factory.id, 'rally', None)
        self.assertEqual(op.__dict__, before)

    def test_rally_rejects_publicly_unreachable_destination(self):
        op, factory = base()
        op.blocked = frozenset((15, y) for y in range(op.size))
        before = deepcopy(op.__dict__)
        with self.assertRaises(ValueError):
            op.command('human', factory.id, 'rally', (18, 5))
        self.assertEqual(op.__dict__, before)

    def test_hidden_rally_occupant_does_not_change_command_acceptance(self):
        op, factory = base()
        target = (18, 5)
        enemy = add(op, 'scout', target, side='android')
        self.assertNotIn(enemy.id, op.visible('human'))
        op.command('human', factory.id, 'rally', target)
        self.assertEqual(op.rally_points[factory.id], target)

    def test_destroyed_factory_removes_footprint_paid_queue_and_rally(self):
        op, factory = base()
        factory.hp = 45
        attacker = add(op, 'warden', (8, 3), side='android')
        op.command('human', factory.id, 'rally', (10, 6))
        op.train('human', factory.id, 'scout')
        paid_balance = op.credits['human']
        op.command('android', attacker.id, 'attack', factory.id)
        footprint = spatial.cells(op, factory)
        op.step()
        self.assertNotIn(factory.id, op.entities)
        self.assertNotIn(factory.id, op.queues)
        self.assertNotIn(factory.id, op.rally_points)
        self.assertTrue(all(op._free(p) for p in footprint))
        self.assertEqual(op.credits['human'], paid_balance)
        self.assertFalse(any(e.kind == 'scout' for e in op.entities.values()))


class FootprintCombatAndCompatibilityTests(unittest.TestCase):
    def test_mutual_multicell_hq_destruction_retains_snapshot_draw(self):
        op = Operation(ruleset=5)
        headquarters = {e.side: e for e in op.entities.values()}
        for hq in headquarters.values(): hq.hp = 45
        human = add(op, 'warden', (20, 21))
        android = add(op, 'warden', (3, 1), side='android')
        op.command('human', human.id, 'attack', headquarters['android'].id)
        op.command('android', android.id, 'attack', headquarters['human'].id)
        op.step()
        self.assertEqual(op.winner, 'draw')
        self.assertFalse(any(e.kind == 'hq' for e in op.entities.values()))
        before = encode(op)
        op.step()
        self.assertEqual(encode(op), before)

    def test_explicit_and_automatic_fire_use_nearest_target_cell(self):
        for command in ('attack', 'hold'):
            with self.subTest(command=command):
                op = Operation(ruleset=5)
                target = add(op, 'factory', (8, 8), side='android')
                unit = add(op, 'scout', (12, 9))
                op.command('human', unit.id, command, target.id if command == 'attack' else None)
                op.step()
                self.assertEqual(target.hp, 178)
                self.assertEqual(unit.pos, (12, 9))

    def test_pursuit_stops_in_range_of_near_edge(self):
        op = Operation(ruleset=5)
        target = add(op, 'factory', (8, 8), side='android')
        unit = add(op, 'scout', (14, 9))
        op.command('human', unit.id, 'attack', target.id)
        op.step(); self.assertEqual(unit.pos, (13, 9))
        op.step(); self.assertEqual(unit.pos, (12, 9))
        op.step(); self.assertEqual(unit.pos, (12, 9))
        self.assertEqual(target.hp, 178)

    def test_visibility_and_public_footprint_do_not_disclose_enemy_factory_state(self):
        op = Operation(ruleset=5)
        target = add(op, 'factory', (8, 8), side='android')
        unit = add(op, 'harvester', (14, 8))
        op.rally_points[target.id] = (10, 14)
        op.queues[target.id] = [['warden', 4]]
        self.assertNotIn(target.id, op.visible('human'))
        unit.pos = (13, 8)
        self.assertIn(target.id, op.visible('human'))
        enemy = next(e for e in op.view('human')['entities'] if e['id'] == target.id)
        self.assertEqual(enemy['footprint'], [3, 2])
        self.assertFalse({'rally', 'production_state', 'service'}.intersection(enemy))
        self.assertNotIn(target.id, op.view('human')['queues'])

    def test_spatial_catalogue_and_owned_projection_are_defensive(self):
        op, factory = base()
        op.command('human', factory.id, 'rally', (10, 6))
        view = op.view('human')
        entry = next(e for e in view['entities'] if e['id'] == factory.id)
        self.assertEqual(entry['rally'], (10, 6))
        self.assertEqual(entry['footprint'], [3, 2])
        entry['production_state']['exit_cells'].clear()
        entry['footprint'][0] = 100
        catalogue = view['catalogue']
        self.assertEqual(catalogue['factory_commands'][0]['id'], 'rally')
        catalogue['factory_commands'].clear()
        self.assertTrue(next(e for e in op.view('human')['entities'] if e['id'] == factory.id)
                        ['production_state']['exit_cells'])
        self.assertEqual(spatial.dimensions(op, 'factory'), (3, 2))
        self.assertTrue(op.catalogue('human')['factory_commands'])

    def test_legacy_versions_do_not_expose_spatial_fields_or_accept_rally(self):
        for version in (1, 2, 3, 4):
            with self.subTest(version=version):
                op = Operation(ruleset=version)
                factory = add(op, 'factory', (4, 2))
                before = encode(op)
                with self.assertRaises(ValueError):
                    op.command('human', factory.id, 'rally', (10, 6))
                self.assertEqual(encode(op), before)
                self.assertEqual(spatial.dimensions(op, 'factory'), (1, 1))
                self.assertNotIn('factory_commands', op.catalogue('human'))
                self.assertTrue(all('footprint' not in e for e in op.view('human')['entities']))

    def test_published_v1_to_v4_checkpoint_and_view_histories_are_unchanged(self):
        # Captured from the hash-verified immutable cycle018 before 019 edits.
        expected = {
            1: '3d8ca0aae4034d80186ec8cff060e1b2e2d93f26c7e4622bd2bbe9a326e5a39f',
            2: '6a275bc4e0eda432f60fddad26302016be6843eeb14e34971872e5461718fca7',
            3: 'a71e554a4bbff57178813942b9d0be1069e1c39cb290049903aba217ba3a4c5c',
            4: 'af36c6e0cf9978666d457d0ef645f52abf83eb450af286c085ca06a9c3e49fab',
        }
        for version, digest in expected.items():
            op = operation_for('spatial019-legacy', 'rocky', ruleset=version)
            history = []
            for index in range(65):
                history.append({'checkpoint': encode(op), 'human': op.view('human'),
                                'android': op.view('android')})
                if index == 64 or op.winner is not None: break
                apply(op, 'auto'); op.android_turn(); op.step()
            self.assertEqual(len(history), 65)
            self.assertEqual(hashlib.sha256(json.dumps(history, sort_keys=True,
                             separators=(',', ':')).encode()).hexdigest(), digest)


if __name__ == '__main__':
    unittest.main()
