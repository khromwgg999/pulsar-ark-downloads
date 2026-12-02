"""Ruleset 3 movement must not plan around undiscovered occupants."""
import hashlib
import unittest
from unittest.mock import patch

from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab.planetary_terrain import operation_for


class VisibilityMovementTests(unittest.TestCase):
    def assert_legal_step(self, op, unit, previous):
        pos=op.entities[unit].pos
        self.assertTrue(op._inside(pos))
        self.assertNotIn(pos,op.blocked)
        self.assertLessEqual(op._distance(previous,pos),1)
        positions=[e.pos for e in op.entities.values()]
        self.assertEqual(len(positions),len(set(positions)))

    def test_hidden_occupied_goal_matches_empty_world_until_discovered(self):
        # Reproduce the tick-49 stop on auto014-rocky-0, then mirror sides.
        # The distant occupied goal must not prevent any uninformed step.
        for side in ('human','android'):
            with self.subTest(side=side):
                other='android' if side=='human' else 'human'
                mirror=lambda p:p if side=='human' else (23-p[0],23-p[1])
                start,goal,remote=map(mirror,((8,3),(11,12),(22,18)))
                worlds=[]
                for occupied in (False,True):
                    op=operation_for('auto014-rocky-0','rocky',ruleset=3)
                    mover=op._add(side,'rover',start)
                    enemy=op._add(other,'scout',goal if occupied else remote)
                    op.command(side,mover,'move',goal)
                    op.tick=49
                    worlds.append(op)
                empty,occupied=worlds
                self.assertNotIn(enemy,occupied.visible(side))
                moves=0
                for _ in range(16):
                    if enemy in occupied.visible(side):break
                    before=occupied.entities[mover].pos
                    self.assertEqual(empty.view(side)['entities'],occupied.view(side)['entities'])
                    empty.step();occupied.step();moves+=1
                    self.assertEqual(empty.entities[mover].pos,occupied.entities[mover].pos)
                    self.assertEqual(occupied._distance(before,occupied.entities[mover].pos),1)
                    self.assert_legal_step(occupied,mover,before)
                self.assertGreater(moves,0)
                self.assertIn(enemy,occupied.visible(side))
                discovered_at=occupied.entities[mover].pos
                self.assertNotEqual(discovered_at,goal)
                # Once discovered, an occupied exact destination remains
                # blocked; the paired empty destination is still reachable.
                for _ in range(4):
                    empty.step();occupied.step()
                    self.assertEqual(occupied.entities[mover].pos,discovered_at)
                    self.assert_legal_step(occupied,mover,discovered_at)
                self.assertEqual(empty.entities[mover].pos,goal)
                self.assertIsNone(empty.entities[mover].order)

    def test_discovered_intermediate_occupant_gets_a_real_detour(self):
        op=Operation(size=16,ruleset=3)
        mover=op._add('human','rover',(3,6))
        enemy=op._add('android','scout',(8,6))
        goal=(12,6)
        op.command('human',mover,'move',goal)
        self.assertNotIn(enemy,op.visible('human'))
        route=[op.entities[mover].pos]
        for _ in range(11):
            op.step()
            self.assert_legal_step(op,mover,route[-1])
            self.assertEqual(op._distance(route[-1],op.entities[mover].pos),1)
            route.append(op.entities[mover].pos)
            if len(route)==2:self.assertIn(enemy,op.visible('human'))
        self.assertEqual(route[-1],goal)
        self.assertNotIn((8,6),route)
        self.assertTrue(any(y!=6 for _,y in route))
        self.assertIsNone(op.entities[mover].order)

    def test_shortest_wall_detour_can_move_away_and_avoids_own_units(self):
        wall={(5,y) for y in range(2,9)}
        op=Operation(size=16,blocked=wall,ruleset=3)
        mover=op._add('human','scout',(4,5))
        op._add('human','harvester',(4,6))
        goal=(6,5)
        op.command('human',mover,'move',goal)
        route=[op.entities[mover].pos]
        for _ in range(10):
            op.step()
            self.assert_legal_step(op,mover,route[-1])
            self.assertEqual(op._distance(route[-1],op.entities[mover].pos),1)
            route.append(op.entities[mover].pos)
        self.assertEqual(route[1],(4,4))
        self.assertGreater(op._distance(route[1],goal),op._distance(route[0],goal))
        self.assertEqual(route[-1],goal)

    def test_edge_corridor_remains_inside_the_map(self):
        wall={(x,2) for x in range(11)}
        op=Operation(size=12,blocked=wall,ruleset=3)
        mover=op._add('human','rover',(0,0))
        goal=(0,3)
        op.command('human',mover,'move',goal)
        route=[op.entities[mover].pos]
        for _ in range(25):
            op.step()
            self.assert_legal_step(op,mover,route[-1])
            self.assertEqual(op._distance(route[-1],op.entities[mover].pos),1)
            route.append(op.entities[mover].pos)
        self.assertIn((11,2),route)
        self.assertEqual(route[-1],goal)

    def test_authoritative_first_step_rejects_a_stale_visibility_snapshot(self):
        op=Operation(size=16,ruleset=3)
        mover=op._add('human','rover',(4,4))
        enemy=op._add('android','scout',(5,4))
        op.command('human',mover,'move',(6,4))
        # A visibility snapshot is planning input, never permission to occupy
        # a cell. Simulate a stale snapshot that omits the adjacent occupant.
        known=op.visible('human')-{enemy}
        with patch.object(op,'visible',return_value=known):op.step()
        self.assertEqual(op.entities[mover].pos,(4,4))
        self.assert_legal_step(op,mover,(4,4))
        # The following fresh observation permits an ordinary legal detour.
        op.step()
        self.assertNotEqual(op.entities[mover].pos,(4,4))
        self.assert_legal_step(op,mover,(4,4))

    def test_v1_v2_checkpoint_history_keeps_published_movement_bytes(self):
        # Recorded from the unmodified published cycle016 packet. Its old
        # hidden-goal stop is intentionally unchanged in both legacy rulesets.
        expected={1:'e712ae639ae01ee7294d43f784f35769c4ed8a6fdc7c0e1ffd13114c2c9b4b55',
                  2:'a55c7f9a69187826e0c2e6000e5095e805bf4b083150bf50c27b32883f45fbb6'}
        for ruleset,digest in expected.items():
            with self.subTest(ruleset=ruleset):
                op=operation_for('auto014-rocky-0','rocky',ruleset=ruleset)
                mover=op._add('human','rover',(8,3))
                op._add('android','scout',(11,12))
                op.command('human',mover,'move',(11,12));op.tick=49
                history=[encode(op)]
                for _ in range(8):op.step();history.append(encode(op))
                self.assertEqual(hashlib.sha256('\n'.join(history).encode()).hexdigest(),digest)
                self.assertEqual(op.entities[mover].pos,(8,3))


if __name__=='__main__':unittest.main()
