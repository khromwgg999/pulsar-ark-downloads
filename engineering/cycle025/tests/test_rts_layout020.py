"""Versioned symmetric geometry and deployment without gameplay bonuses."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from pulsarark_lab import planetary_layout as layout


def operation(size=24, version=6, swapped=False):
    starts = layout.initial_starts(size)
    if swapped:
        starts = {'human': starts['android'], 'android': starts['human']}
    return SimpleNamespace(size=size, ruleset=version, starts=starts,
                           objective=(size // 2, size // 2), tick=0)


def footprint(pos, width, height):
    return {(pos[0] + dx, pos[1] + dy)
            for dx in range(width) for dy in range(height)}


class ObjectiveLayoutTests(unittest.TestCase):
    def test_even_and_odd_central_geometry_is_explicit(self):
        self.assertEqual(layout.objective_core(24),
                         ((11, 11), (11, 12), (12, 11), (12, 12)))
        self.assertEqual(layout.objective_core(25), ((12, 12),))
        self.assertEqual(set(layout.capture_cells(24)),
                         {(10, 11), (10, 12), (11, 10), (11, 11),
                          (11, 12), (11, 13), (12, 10), (12, 11),
                          (12, 12), (12, 13), (13, 11), (13, 12)})
        self.assertEqual(set(layout.capture_cells(25)),
                         {(12, 12), (11, 12), (13, 12), (12, 11), (12, 13)})

    def test_all_supported_sizes_have_rotationally_invariant_objectives(self):
        for size in range(12, 65):
            with self.subTest(size=size):
                core = layout.objective_core(size)
                zone = layout.capture_cells(size)
                self.assertEqual(len(core), 4 if size % 2 == 0 else 1)
                self.assertEqual(len(zone), 12 if size % 2 == 0 else 5)
                self.assertEqual({(size-1-x, size-1-y) for x, y in core}, set(core))
                self.assertEqual({(size-1-x, size-1-y) for x, y in zone}, set(zone))
                self.assertTrue(all(0 <= x < size and 0 <= y < size for x, y in zone))

    def test_resources_and_headquarters_do_not_overlap_each_other_or_capture(self):
        for size in range(12, 65):
            with self.subTest(size=size):
                ore = layout.initial_deposits(size)
                starts = layout.initial_starts(size)
                headquarters = [footprint(p, 2, 2) for p in starts.values()]
                zone = set(layout.capture_cells(size))
                self.assertEqual(len(ore), 4)
                self.assertEqual(sum(ore.values()), 460)
                self.assertEqual(sorted(ore.values()), [50, 50, 180, 180])
                self.assertEqual({(size-1-x, size-1-y): n for (x, y), n in ore.items()}, ore)
                self.assertTrue(headquarters[0].isdisjoint(headquarters[1]))
                self.assertTrue(set(ore).isdisjoint(set.union(*headquarters)))
                self.assertTrue(zone.isdisjoint(set(ore) | set.union(*headquarters)))

    def test_paired_contested_resource_keeps_the_historical_total(self):
        self.assertEqual(layout.initial_deposits(24),
                         {(3, 3): 180, (20, 20): 180, (9, 12): 50, (14, 11): 50})

    def test_v6_objective_queries_use_versioned_core_instead_of_marker(self):
        for size in (12, 13, 24, 25, 64):
            op = operation(size)
            op.objective = (0, 0)  # Old marker is not the v6 capture authority.
            self.assertEqual(layout.objective_cells(op), layout.objective_core(size))
            self.assertEqual(layout.zone_cells(op), layout.capture_cells(size))
            for x in range(size):
                for y in range(size):
                    self.assertEqual(layout.in_capture_zone(op, (x, y)),
                                     (x, y) in layout.capture_cells(size))
            human = layout.initial_starts(size)['human']
            opposite = (size-1-human[0], size-1-human[1])
            self.assertEqual(layout.distance_to_objective(op, human),
                             layout.distance_to_objective(op, opposite))

    def test_legacy_queries_preserve_saved_point_and_cross(self):
        for version in range(1, 6):
            op = operation(version=version)
            op.objective = (7, 8)
            self.assertEqual(layout.objective_cells(op), ((7, 8),))
            self.assertEqual(layout.zone_cells(op),
                             ((7, 8), (8, 8), (6, 8), (7, 9), (7, 7)))
            self.assertEqual(layout.distance_to_objective(op, (12, 12)), 9)
            self.assertTrue(layout.in_capture_zone(op, (8, 8)))
            self.assertFalse(layout.in_capture_zone(op, (8, 9)))
            self.assertEqual(layout.local_key(op, 'android', (20, 18), 'factory'), (20, 18))

    def test_invalid_sizes_fail_before_a_layout_is_created(self):
        for size in (True, False, 12.0, '24', None, 11, 193):
            for function in (layout.objective_core, layout.capture_cells,
                             layout.initial_starts, layout.initial_deposits):
                with self.subTest(size=size, function=function.__name__):
                    with self.assertRaises(ValueError):
                        function(size)


class SpatialOrderingTests(unittest.TestCase):
    def test_rectangular_anchor_rotation_matches_every_occupied_cell(self):
        self.assertEqual(layout.mirror(24, (3, 1), (3, 2)), (18, 21))
        for size in (12, 13, 24, 25, 64):
            for width, height in ((1, 1), (2, 2), (3, 2)):
                for pos in ((0, 0), (1, 2), (size-width, size-height)):
                    turned = layout.mirror(size, pos, (width, height))
                    expected = {(size-1-x, size-1-y) for x, y in footprint(pos, width, height)}
                    self.assertEqual(footprint(turned, width, height), expected)
                    self.assertEqual(layout.mirror(size, turned, (width, height)), pos)

    def test_local_frame_follows_physical_sector_after_deployment_exchange(self):
        for swapped in (False, True):
            op = operation(swapped=swapped)
            northwest = 'android' if swapped else 'human'
            southeast = 'human' if swapped else 'android'
            for kind, size in ((None, (1, 1)), ('hq', (2, 2)),
                               ('refinery', (2, 2)), ('factory', (3, 2)),
                               ('scout', (1, 1))):
                pos = (3, 1)
                opposite = layout.mirror(op.size, pos, size)
                self.assertEqual(layout.local_key(op, northwest, pos, kind), pos)
                self.assertEqual(layout.local_key(op, southeast, opposite, kind), pos)

    def test_mirrored_building_candidates_have_identical_local_order(self):
        op = operation()
        candidates = [(x, y) for x in range(8) for y in range(8)]
        opposite = [layout.mirror(24, p, (3, 2)) for p in reversed(candidates)]
        first = sorted(candidates, key=lambda p: layout.local_key(op, 'human', p, 'factory'))
        second = sorted(opposite, key=lambda p: layout.local_key(op, 'android', p, 'factory'))
        self.assertEqual(second, [layout.mirror(24, p, (3, 2)) for p in first])

    def test_local_order_can_rank_boundary_neighbors_before_inside_filter(self):
        op = operation()
        for pos in ((-1, 0), (24, 0), (0, -1), (0, 24)):
            self.assertEqual(layout.local_key(op, 'human', pos), pos)
            self.assertEqual(layout.local_key(op, 'android', pos),
                             (23-pos[0], 23-pos[1]))

    def test_turn_priority_rotates_every_tick_and_repeats_after_four(self):
        op = operation()
        expected = ((3, 7), (7, 20), (20, 16), (16, 3))
        for tick in range(12):
            op.tick = tick
            self.assertEqual(layout.turn_key(op, (3, 7)), expected[tick % 4])
        cells = ((3, 7), (7, 20), (20, 16), (16, 3))
        winners = []
        for tick in range(4):
            op.tick = tick
            winners.append(min(cells, key=lambda p: layout.turn_key(op, p)))
        self.assertEqual(set(winners), set(cells))

    def test_mirror_rejects_malformed_or_outside_footprints(self):
        for pos, dimensions in [((True, 1), (1, 1)), ((1.0, 2), (1, 1)),
                                ((-1, 0), (1, 1)), ((23, 23), (2, 2)),
                                ((0, 0), (0, 1)), ((0, 0), (True, 1)),
                                ((0,), (1, 1)), ((0, 0), (1,))]:
            with self.subTest(pos=pos, dimensions=dimensions):
                with self.assertRaises(ValueError):
                    layout.mirror(24, pos, dimensions)


class DeploymentTests(unittest.TestCase):
    def test_both_assignments_accept_lists_and_return_independent_tuples(self):
        for size in (12, 13, 24, 25, 64):
            op = operation(size)
            for swapped in (False, True):
                expected = operation(size, swapped=swapped).starts
                data = {side: list(pos) for side, pos in expected.items()}
                restored = layout.validate_deployment(op, data)
                self.assertEqual(restored, expected)
                data['human'][0] = 0
                self.assertEqual(restored, expected)

    def test_arbitrary_duplicates_extra_sides_and_nonnumeric_sectors_are_rejected(self):
        op = operation()
        invalid = [None, [], {}, {'human': [1, 1]},
                   {'human': [1, 1], 'android': [21, 21], 'third': [1, 1]},
                   {'human': [1, 1], 'android': [1, 1]},
                   {'human': [0, 0], 'android': [21, 21]},
                   {'human': [True, 1], 'android': [21, 21]},
                   {'human': [1.0, 1], 'android': [21, 21]},
                   {'human': [1, 1], 'android': [23, 23]},
                   {'human': [1, 1], 'android': [-1, -1]},
                   {'human': [1, 1], 'android': [21, 21, 0]},
                   {'human': '11', 'android': [21, 21]}]
        for data in invalid:
            with self.subTest(data=data):
                before = deepcopy(op.__dict__)
                data_before = deepcopy(data)
                with self.assertRaises(ValueError):
                    layout.validate_deployment(op, data)
                self.assertEqual(op.__dict__, before)
                self.assertEqual(data, data_before)

    def test_helpers_do_not_read_entities_or_vision_or_mutate_saved_state(self):
        op = operation()
        op.visible = lambda *_: self.fail('layout inspected visibility')
        op.entities = object()
        before = {k: deepcopy(v) for k, v in op.__dict__.items() if k not in ('visible', 'entities')}
        layout.validate_deployment(op, {'human': [21, 21], 'android': [1, 1]})
        layout.local_key(op, 'android', (18, 21), 'factory')
        layout.turn_key(op, (18, 21))
        layout.objective_cells(op); layout.zone_cells(op)
        layout.distance_to_objective(op, (3, 3)); layout.in_capture_zone(op, (11, 11))
        self.assertEqual({k: v for k, v in op.__dict__.items() if k not in ('visible', 'entities')}, before)
        first = layout.initial_deposits(24)
        first[(3, 3)] = 0
        self.assertEqual(layout.initial_deposits(24)[(3, 3)], 180)


if __name__ == '__main__':
    unittest.main()
