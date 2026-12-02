"""Ruleset-4 objective orders retain cargo economics and the published v3 AI."""
from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch

from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_operations import Operation,UNITS
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import planetary_autopilot as ai


class ObjectiveStrategyTests(unittest.TestCase):
    def battle(self,side='human',kind='rover',position=(8,8),blocked=()):
        op=Operation(ruleset=4,blocked=blocked)
        op.credits[side]=0
        unit=op._add(side,kind,position)
        return op,unit

    def economy(self,side='human'):
        op=Operation(ruleset=4)
        def pos(point):
            return point if side=='human' else (op.size-1-point[0],op.size-1-point[1])
        op._add(side,'generator',pos((0,1)))
        op._add(side,'refinery',pos((1,0)))
        factory=op._add(side,'factory',pos((1,2)))
        miner=op._add(side,'harvester',pos((2,0)))
        scout=op._add(side,'scout',pos((5,5)))
        source=pos((3,0));op.deposits[source]=15
        op.tick=3;op.credits[side]=40
        return op,factory,miner,scout,source

    def test_both_sides_hold_the_point_instead_of_pursuing_a_visible_decoy(self):
        for side in ('human','android'):
            with self.subTest(side=side):
                other='android' if side=='human' else 'human'
                op,unit=self.battle(side,'scout',(11,12))
                enemy=op._add(other,'warden',(14,12))
                op.command(side,unit,'attack',enemy)
                self.assertIn(enemy,op.visible(side))
                self.assertEqual(ai.apply_side(op,side,'auto'),1)
                self.assertEqual(op.entities[unit].order,('hold',(11,12)))
                for _ in range(7):
                    self.assertEqual(ai.apply_side(op,side,'auto'),0)
                    op.step()
                    self.assertEqual(op.entities[unit].pos,(11,12))
                self.assertEqual(op.capture[side],7)
                self.assertEqual(op.entities[unit].hp,UNITS['scout'][1])
                self.assertEqual(op.credits[side],0)

    def test_attack_move_fires_on_an_approach_and_resumes_its_reserved_goal(self):
        op,unit=self.battle(position=(8,12))
        enemy=op._add('android','harvester',(10,12))
        self.assertEqual(ai.apply(op,'auto'),1)
        route=op.entities[unit].order
        self.assertEqual(route[0],'attack_move')
        self.assertLessEqual(op._distance(route[1],op.objective),1)
        op.step()
        self.assertEqual(op.entities[unit].pos,(8,12))
        self.assertLess(op.entities[enemy].hp,UNITS['harvester'][1])
        for _ in range(45):
            self.assertEqual(ai.apply(op,'auto'),0)
            op.step()
            if op.entities[unit].order[0]=='hold':break
            self.assertEqual(op.entities[unit].order,route)
        self.assertNotIn(enemy,op.entities)
        self.assertEqual(op.entities[unit].pos,route[1])
        self.assertEqual(op.entities[unit].order,('hold',route[1]))

    def test_distinct_approaches_obey_budget_and_do_not_reissue_unchanged_orders(self):
        op,first=self.battle(position=(8,8))
        second=op._add('human','scout',(10,7))
        third=op._add('human','warden',(9,9))
        self.assertEqual(ai.apply(op,'auto',2),2)
        initial={uid:op.entities[uid].order for uid in (first,second)}
        self.assertIsNone(op.entities[third].order)
        self.assertEqual(ai.apply(op,'auto',2),1)
        self.assertEqual({uid:op.entities[uid].order for uid in initial},initial)
        orders=[op.entities[uid].order for uid in (first,second,third)]
        self.assertTrue(all(order[0]=='attack_move' for order in orders))
        self.assertEqual(len({order[1] for order in orders}),3)
        self.assertTrue(all(op._distance(order[1],op.objective)<=1 for order in orders))
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto'),0)
            command.assert_not_called()

    def test_visible_center_defender_is_contested_without_reading_capture_counter(self):
        states=[]
        for counter in (0,11):
            op,unit=self.battle(position=(12,9))
            enemy=op._add('android','warden',(12,11))
            op.capture['android']=counter
            self.assertEqual(ai.apply(op,'auto'),1)
            order=op.entities[unit].order
            self.assertEqual(order[0],'move')
            self.assertIn(enemy,op.visible('human'))
            route=[op.entities[unit].pos]
            for _ in range(8):
                self.assertEqual(ai.apply(op,'auto'),0)
                self.assertEqual(op.entities[unit].order,order)
                op.step();route.append(op.entities[unit].pos)
                if op._distance(op.entities[unit].pos,op.objective)<=1:break
            self.assertLessEqual(op._distance(op.entities[unit].pos,op.objective),1)
            self.assertEqual(op.capture['android'],0)
            self.assertIsNone(op.winner)
            self.assertEqual(ai.apply(op,'auto'),1)
            self.assertEqual(op.entities[unit].order,('hold',op.entities[unit].pos))
            states.append((order,route))
        self.assertEqual(states[0],states[1])

    def test_contest_move_becomes_attack_move_when_the_known_defender_leaves(self):
        op,unit=self.battle(position=(12,8))
        enemy=op._add('android','warden',(12,11))
        ai.apply(op,'auto')
        self.assertEqual(op.entities[unit].order[0],'move')
        op.entities[enemy].pos=(13,10)  # Still visible, now outside the point.
        self.assertIn(enemy,op.visible('human'))
        self.assertEqual(ai.apply(op,'auto'),1)
        self.assertEqual(op.entities[unit].order[0],'attack_move')
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto'),0)
            command.assert_not_called()

    def test_full_point_uses_support_then_fills_a_newly_free_capture_cell(self):
        op,unit=self.battle(position=(8,12))
        guards={}
        for pos in sorted({op.objective,*op._neighbors(op.objective)}):
            uid=op._add('human','scout',pos);guards[pos]=uid
            op.command('human',uid,'hold',None)
        self.assertEqual(ai.apply(op,'auto'),1)
        order=op.entities[unit].order
        self.assertEqual(order[0],'attack_move')
        self.assertTrue(1<op._distance(order[1],op.objective)<=UNITS['rover'][2])
        for _ in range(5):
            self.assertEqual(ai.apply(op,'auto'),0)
            op.step()
            if op.entities[unit].order[0]=='hold':break
        self.assertEqual(op.entities[unit].order,('hold',op.entities[unit].pos))
        self.assertEqual(ai.apply(op,'auto'),0)
        del op.entities[guards[(11,12)]]
        self.assertEqual(ai.apply(op,'auto'),1)
        self.assertEqual(op.entities[unit].order,('attack_move',(11,12)))

    def test_no_known_route_holds_without_repeating_until_a_route_opens(self):
        wall={(4,5),(6,5),(5,4),(5,6)}
        op,unit=self.battle(position=(5,5),blocked=wall)
        self.assertEqual(ai.apply(op,'auto'),1)
        self.assertEqual(op.entities[unit].order,('hold',(5,5)))
        self.assertEqual(ai.apply(op,'auto'),0)
        op.blocked=frozenset(wall-{(5,6)})
        self.assertEqual(ai.apply(op,'auto'),1)
        self.assertEqual(op.entities[unit].order[0],'attack_move')

    def test_hidden_enemy_state_does_not_change_orders_or_production_intentions(self):
        first,unit=self.battle(position=(3,7))
        enemy=first._add('android','warden',first.objective)
        factory=first._add('android','factory',(21,21))
        other=deepcopy(first)
        other.entities[enemy].pos=(20,20)
        other.credits['android']=9999
        other.queues[factory]=[['rover',3]]
        other.production_plans['android']={'unit':'warden','reason':'siege_support','since_tick':0}
        first.capture['android']=14
        for op in (first,other):self.assertNotIn(enemy,op.visible('human'))
        self.assertEqual(first.view('human'),other.view('human'))
        self.assertEqual(ai.apply(first,'auto'),ai.apply(other,'auto'))
        self.assertEqual(first.entities[unit].order,other.entities[unit].order)
        self.assertEqual(first.production_plans['human'],other.production_plans['human'])
        self.assertEqual(first.view('human'),other.view('human'))

    def test_assist_retains_stop_hold_attack_move_and_loaded_job_without_spending(self):
        op,factory,miner,scout,source=self.economy()
        stopped=op._add('human','rover',(6,5))
        marching=op._add('human','warden',(7,5))
        idle=op._add('human','scout',(4,7))
        op.command('human',stopped,'stop',None)
        op.command('human',scout,'hold',None)
        op.command('human',marching,'attack_move',(13,12))
        op.command('human',miner,'harvest',source)
        op.deposits[source]-=5
        op.entities[miner].cargo=5
        op.logistics_totals['human']['extracted']=5
        op.credits['human']=500
        op.production_plans['human']={'unit':'warden','reason':'siege_support','since_tick':1}
        orders={uid:op.entities[uid].order for uid in (stopped,scout,marching,miner)}
        plans=deepcopy(op.production_plans);queues=deepcopy(op.queues)
        self.assertEqual(ai.apply(op,'assist'),1)
        self.assertEqual({uid:op.entities[uid].order for uid in orders},orders)
        self.assertEqual(op.entities[miner].cargo,5)
        self.assertIsNotNone(op.entities[idle].order)
        self.assertEqual(op.credits['human'],500)
        self.assertEqual(op.production_plans,plans)
        self.assertEqual(op.queues,queues)
        self.assertNotIn(factory,op.queues)

    def test_budget_is_shared_with_construction_and_clamped_for_a_large_army(self):
        op,unit=self.battle();op.credits['human']=260
        self.assertEqual(ai.apply(op,'auto',1),1)
        self.assertEqual(op.credits['human'],220)
        self.assertIsNone(op.entities[unit].order)
        many=Operation(ruleset=4);many.credits['human']=0
        ids=[many._add('human','scout',(5+2*(i%5),5+2*(i//5))) for i in range(20)]
        self.assertEqual(ai.apply(many,'auto',16),16)
        self.assertEqual(sum(many.entities[uid].order is not None for uid in ids),16)
        self.assertEqual(many.credits['human'],0)

    def test_manual_zero_budget_and_invalid_inputs_leave_state_untouched(self):
        op,unit=self.battle()
        before=encode(op)
        self.assertEqual(ai.apply(op,'manual'),0)
        self.assertEqual(ai.apply_side(op,'human','auto',0),0)
        for side,mode,budget in (('observer','auto',16),(True,'auto',16),('human','bad',16),
                                ('human','auto',True),('human','auto',17),('human','auto',-1)):
            with self.subTest(side=side,mode=mode,budget=budget),self.assertRaises(ValueError):
                ai.apply_side(op,side,mode,budget)
        self.assertEqual(encode(op),before)
        self.assertIsNone(op.entities[unit].order)

    def test_v4_still_saves_for_a_rover_and_pays_only_after_real_delivery(self):
        for side in ('human','android'):
            with self.subTest(side=side):
                op,factory,miner,_,source=self.economy(side)
                op.command(side,miner,'harvest',source)
                for _ in range(5):
                    ai.apply_side(op,side,'auto')
                    self.assertEqual(op.credits[side],40)
                    self.assertEqual(op.production_plans[side]['unit'],'rover')
                    self.assertNotIn(factory,op.queues)
                    op.step()
                self.assertEqual(op.logistics_totals[side]['delivered'],15)
                self.assertEqual(op.credits[side],55)
                ai.apply_side(op,side,'auto')
                self.assertEqual(op.queues[factory],[['rover',3]])
                self.assertEqual(op.credits[side],0)

    def test_published_v3_full_battle_histories_and_views_are_unchanged(self):
        # These hashes were obtained from the verified, unmodified cycle017
        # packet, independently of this implementation. Include every state.
        cases=(('rocky',0,'aa014c2702064230e5d219d1800f5cd1a321886b3560a73317cef3404bbd2b3b'),
               ('ice',3,'e4e05d511a511d2a943a555036f9e64d3754b52e3998b60d8b26b267649bd962'))
        views_hash='d24b957b7e66b183424d7aec5017550630e59ef152720e707d2b8daf21f00691'
        for kind,seed,expected in cases:
            with self.subTest(kind=kind,seed=seed):
                op=operation_for(f'auto014-{kind}-{seed}',kind,ruleset=3)
                history=[encode(op)]
                views=[json.dumps(op.view('human'),sort_keys=True,separators=(',',':'))]
                for _ in range(150):
                    if op.winner is not None:break
                    ai.apply(op,'auto');op.android_turn();op.step()
                    history.append(encode(op))
                    views.append(json.dumps(op.view('human'),sort_keys=True,separators=(',',':')))
                self.assertEqual((op.winner,op.tick),('android',94))
                self.assertEqual(hashlib.sha256('\n'.join(history).encode()).hexdigest(),expected)
                self.assertEqual(hashlib.sha256('\n'.join(views).encode()).hexdigest(),views_hash)


if __name__=='__main__':unittest.main()
