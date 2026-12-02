"""Large-map planning keeps fog, footprints and routes while bounding work."""
from collections import deque
from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch

from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab.planetary_tactics import visible_distances, approach_distance
from pulsarark_lab import planetary_autopilot as ai
from pulsarark_lab import planetary_spatial as spatial
from pulsarark_lab import rts_strategy as strategy


def reference_distances(size, origin, blocked):
    """Independent tuple BFS used only as an exact shortest-distance oracle."""
    result = {origin: 0}
    pending = deque([origin])
    while pending:
        x, y = pending.popleft()
        for point in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if (0 <= point[0] < size and 0 <= point[1] < size
                    and point not in blocked and point not in result):
                result[point] = result[x, y] + 1
                pending.append(point)
    return result


class WorldPathingTests(unittest.TestCase):
    def add(self, op, side, kind, pos, ready=0):
        uid = op._add(side, kind, pos)
        op.entities[uid].ready = ready
        return op.entities[uid]

    def test_distances_match_shortest_detours_and_known_full_footprints(self):
        op = Operation(24, {(8, y) for y in range(24) if y != 7}, ruleset=10)
        unit = self.add(op, "human", "scout", (5, 5))
        parked = self.add(op, "human", "rover", (6, 5))
        moving = self.add(op, "human", "scout", (5, 6))
        moving.order = ("move", (7, 6))
        observed = self.add(op, "android", "rover", (7, 5))
        factory = self.add(op, "android", "factory", (10, 6), ready=10)
        hidden = self.add(op, "android", "warden", (16, 5))
        visible = {unit.id, parked.id, moving.id, observed.id, factory.id}
        blocked = set(op.blocked)
        own_hq = next(e for e in op.entities.values() if e.side == "human" and e.kind == "hq")
        for entity in (own_hq, parked, observed, factory):
            blocked.update(spatial.cells(op, entity))
        actual = visible_distances(op, unit, visible)
        self.assertEqual(actual, reference_distances(op.size, unit.pos, blocked))
        self.assertIn(moving.pos, actual)
        self.assertIn(hidden.pos, actual)
        self.assertNotIn(parked.pos, actual)
        self.assertFalse(set(spatial.cells(op, factory)).intersection(actual))
        self.assertGreater(actual[(10, 5)], op._distance(unit.pos, (10, 5)))
        self.assertEqual(approach_distance(actual, parked.pos, 1), 0)

    def test_distance_fields_do_not_leak_hidden_entities_or_keep_stale_blockers(self):
        op = Operation(64, ruleset=10)
        unit = self.add(op, "human", "scout", (5, 5))
        hidden = self.add(op, "android", "factory", (48, 8))
        self.assertNotIn(hidden.id, op.visible("human"))
        original = visible_distances(op, unit, op.visible("human"))
        hidden.pos = (36, 8)
        hidden.hp = 1
        hidden.order = None
        op.credits["android"] = 9999
        self.assertNotIn(hidden.id, op.visible("human"))
        self.assertEqual(original, visible_distances(op, unit, op.visible("human")))
        # The immutable topology may be cached, but neither terrain nor own
        # stopped/moving intentions may survive across a new query.
        friend = self.add(op, "human", "rover", (6, 5))
        self.assertNotIn(friend.pos, visible_distances(op, unit, op.visible("human")))
        friend.order = ("move", (9, 5))
        self.assertIn(friend.pos, visible_distances(op, unit, op.visible("human")))
        op.blocked = frozenset({(7, 5)})
        self.assertNotIn((7, 5), visible_distances(op, unit, op.visible("human")))

    def test_components_keep_exact_historical_connectivity_and_labels(self):
        blocked = {(7, y) for y in range(24)} | {(x, 8) for x in range(8, 24)}
        op = Operation(24, blocked, ruleset=10)
        modern = strategy._regions(op, blocked)
        old = deepcopy(op)
        old.ruleset = 9
        self.assertEqual(modern, strategy._regions(old, blocked))
        self.assertEqual(len(set(modern.values())), 3)
        self.assertNotEqual(modern[(6, 6)], modern[(8, 6)])
        self.assertNotEqual(modern[(8, 6)], modern[(8, 9)])

    def test_local_candidates_equal_exhaustive_legal_order_and_extend_full_footprints(self):
        op = Operation(24, ruleset=10)
        self.add(op, "human", "factory", (15, 5))
        self.add(op, "human", "generator", (6, 18), ready=50)
        visible = op.visible("human")
        old = deepcopy(op)
        old.ruleset = 9
        for kind in ("generator", "refinery", "factory"):
            with self.subTest(kind=kind):
                actual = list(strategy._build_cells(op, "human", visible, kind))
                expected = strategy._build_cells(old, "human", visible, kind)
                self.assertEqual(actual, expected)
                self.assertIn((19, 6), actual)  # distance 2 from factory's far edge
                self.assertNotIn((6, 20), actual)  # incomplete extension is not a source

    def test_first_large_map_build_does_not_scan_the_map_or_validate_unused_routes(self):
        for size in (64, 128, 192):
            with self.subTest(size=size):
                op = Operation(size, ruleset=10)
                visible = op.visible("human")
                with patch.object(spatial, "buildable", wraps=spatial.buildable) as geometry, \
                        patch.object(strategy, "_base_routes_open", wraps=strategy._base_routes_open) as routes:
                    candidates = strategy._build_cells(op, "human", visible, "generator")
                    self.assertEqual(routes.call_count, 0)
                    pos = next(candidates)
                    self.assertEqual(routes.call_count, 1)
                    self.assertLessEqual(geometry.call_count, 64)
                self.assertTrue(spatial.buildable(op, "human", "generator", pos, known=True))
                # First successful build consumes the iterator only once in
                # the real controller; no candidate-array work is deferred
                # into checkpoint serialization.
                self.assertFalse(any(key.startswith("_world") for key in vars(op)))

    def test_valid_local_build_cannot_seal_only_base_route_to_ore_and_objective(self):
        op = Operation(24, {(6, y) for y in range(24) if y != 6}, ruleset=10)
        self.add(op, "human", "generator", (4, 6))
        self.assertTrue(spatial.buildable(op, "human", "generator", (6, 6), known=True))
        legal = list(strategy._build_cells(op, "human", op.visible("human"), "generator"))
        self.assertNotIn((6, 6), legal)
        self.assertTrue(legal)

    def test_factory_rally_uses_nearby_ring_and_keeps_the_exact_reachable_choice(self):
        for size in (64, 192):
            with self.subTest(size=size):
                op = Operation(size, ruleset=10)
                factory = self.add(op, "human", "factory", (5, 5))
                old = deepcopy(op)
                old.ruleset = 9
                expected, actual = [], []

                def record(target):
                    def issue(_fn, *args):
                        target.append(args)
                        return True
                    return issue

                strategy._set_factory_rallies(old, "human", old.visible("human"), record(expected))
                with patch.object(spatial, "distance", wraps=spatial.distance) as distance:
                    strategy._set_factory_rallies(op, "human", op.visible("human"), record(actual))
                    self.assertLess(distance.call_count, 300)
                self.assertEqual(actual, expected)
                self.assertEqual(len(actual), 1)
                self.assertEqual(actual[0][:3], ("human", factory.id, "rally"))

    def test_hidden_buildings_do_not_change_placement_choices(self):
        op = Operation(64, ruleset=10)
        hidden = self.add(op, "android", "factory", (48, 8))
        initial = list(strategy._build_cells(op, "human", op.visible("human"), "refinery"))
        hidden.pos = (36, 8)
        self.assertNotIn(hidden.id, op.visible("human"))
        self.assertEqual(initial, list(strategy._build_cells(op, "human", op.visible("human"), "refinery")))

    def test_all_legacy_auto_checkpoints_and_both_views_stay_byte_exact(self):
        # Captured before either planner optimization, from 13 states of the
        # same 12-tick ordinary match. This covers serialized state AND fogged
        # projections for every previously supported ruleset (7 is absent).
        expected = {
            1: "0a861d0d202e557522466f7f39f0a1286baa97c13bedd4ca769474cfef0dbdc1",
            2: "bb31d0ced50a52cc33dc4786e7004e32bdce0428272d479d802e4413b340f4de",
            3: "ce47134b73270352aa3d2a0b236426b946ef9ece10e4b2d9c45d6040e79dc15f",
            4: "9761f8ffbbd4fe369cd9dcf6b6f5679760ee4713f0612706ad2c4896f0bd7e7c",
            5: "39fb4ea01bb58b5d5daa1f417cf47e7f9cc13f61aa80d12d7338ff650fcca64a",
            6: "e2cb9dd49b276a55ba8307d047315931d186ac440f968c5efe6eec457d4e685a",
            8: "f213bae9b5fa4e726f1444c073f9eddd583c815d7ebe3750ad9d321ed9813a39",
            9: "30956d2472ad7fbcdae72be232d95d4203f3868b94cb5c332cf7d2a9c9ec5f04",
        }
        for ruleset, digest in expected.items():
            with self.subTest(ruleset=ruleset):
                op = operation_for("world-pathing-legacy024", "rocky", ruleset=ruleset)
                states = []
                for _ in range(12):
                    states.append([encode(op), op.view("human"), op.view("android")])
                    if op.winner is not None:
                        break
                    ai.apply(op, "auto")
                    op.android_turn()
                    op.step()
                states.append([encode(op), op.view("human"), op.view("android")])
                actual = hashlib.sha256(json.dumps(states, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                self.assertEqual(actual, digest)


if __name__ == "__main__":
    unittest.main()
