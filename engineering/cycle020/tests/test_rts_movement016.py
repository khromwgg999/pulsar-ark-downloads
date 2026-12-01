"""RTS2 resolves a reproduced pursuit loop while retaining shortest-path BFS."""
import unittest

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import Operation


class MovementTieBreakTests(unittest.TestCase):
    def pursuit(self,ruleset=2):
        op=Operation(ruleset=ruleset)
        op._add('human','refinery',(1,0))
        miner=op._add('human','harvester',(10,8))
        pursuer=op._add('android','scout',(11,11))
        op.command('human',miner,'harvest',(10,12))
        op.command('android',pursuer,'attack',miner)
        return op,miner,pursuer

    def test_v2_miner_reaches_deposit_despite_moving_pursuer(self):
        op,miner,_=self.pursuit()
        credits=op.credits['human']
        for _ in range(6):
            previous=op.entities[miner].pos
            op.step()
            self.assertLessEqual(op._distance(previous,op.entities[miner].pos),1)
        self.assertLessEqual(op._distance(op.entities[miner].pos,(10,12)),1)
        self.assertEqual(op.credits['human'],credits+5)
        self.assertEqual(op.deposits[(10,12)],95)
        self.assertLess(op.entities[miner].hp,90)  # Pursuit still deals normal damage.

    def test_v1_preserves_its_original_tie_order(self):
        op,miner,pursuer=self.pursuit(1)
        # Recorded legacy behavior; the correction is opt-in with ruleset 2.
        op.step()
        self.assertEqual((op.entities[miner].pos,op.entities[pursuer].pos),
                         ((11,8),(10,11)))
        op.step()
        self.assertEqual((op.entities[miner].pos,op.entities[pursuer].pos),
                         ((10,8),(11,11)))

    def test_v2_shortest_detour_moves_away_and_respects_occupancy(self):
        wall={(5,y) for y in range(2,9)}
        op=Operation(size=16,blocked=wall,ruleset=2)
        uid=op._add('human','scout',(4,5))
        occupant=op._add('human','harvester',(4,6))
        goal=(6,5)
        op.command('human',uid,'move',goal)
        route=[op.entities[uid].pos]
        # The direct distance is 2. The shortest legal route around the wall
        # is 10 steps, through y=1; y=9 is longer with the occupied (4,6).
        for _ in range(10):
            op.step()
            pos=op.entities[uid].pos
            self.assertEqual(op._distance(route[-1],pos),1)
            self.assertNotIn(pos,wall)
            self.assertNotEqual(pos,op.entities[occupant].pos)
            route.append(pos)
        self.assertEqual(route[1],(4,4))
        self.assertGreater(op._distance(route[1],goal),op._distance(route[0],goal))
        self.assertEqual(route[-1],goal)
        self.assertIsNone(op.entities[uid].order)

    def test_v2_pursuit_continues_identically_after_checkpoint(self):
        op,miner,_=self.pursuit()
        op.step();op.step()
        restored=decode(encode(op))
        for _ in range(10):
            op.step();restored.step()
            self.assertEqual(encode(restored),encode(op))
        self.assertEqual(restored.entities[miner].pos,op.entities[miner].pos)
        self.assertEqual(restored.credits['human'],295)


if __name__=='__main__':unittest.main()
