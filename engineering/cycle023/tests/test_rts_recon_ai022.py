"""Ruleset-8 patrols use observed records, shared orders and one spare scout.

These are bounded tactical fixtures, not paid matches or balance measurements.
Contacts are created by real visibility samples before observers withdraw.
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

from pulsarark_lab import planetary_autopilot as ai
from pulsarark_lab import planetary_recon as recon
from pulsarark_lab import planetary_layout as layout
from pulsarark_lab import rts_rules
from pulsarark_lab.planetary_operations import Operation


class ReconAutopilot022Tests(unittest.TestCase):
    def remembered_contact(self,side='human'):
        op=Operation(ruleset=rts_rules.RECON_VERSION)
        op.credits={key:0 for key in op.starts}
        enemy_side='android' if side=='human' else 'human'
        def pos(point):
            return point if side=='human' else layout.mirror(op.size,point)
        holder=op._add(side,'rover',pos((10,11)))
        scout=op._add(side,'scout',pos((16,5)))
        enemy=op._add(enemy_side,'scout',pos((18,5)))
        op.command(side,holder,'hold',None)
        op.command(enemy_side,enemy,'stop',None)
        op.step()
        self.assertIn(enemy,op.visible(side))
        self.assertIn(enemy,op.recon_contacts[side])
        # The fixture relocates only its observer. The second trusted sample
        # must keep the previously witnessed location after sight is lost.
        op.entities[scout].pos=pos((4,5))
        op.step()
        self.assertNotIn(enemy,op.visible(side))
        records=recon.contacts(op,side)
        self.assertEqual([record['id'] for record in records],[enemy])
        self.assertEqual(records[0]['pos'],pos((18,5)))
        return op,holder,scout,enemy

    def test_one_spare_scout_checks_last_observed_position_for_both_sides(self):
        for side in ('human','android'):
            with self.subTest(side=side):
                op,holder,scout,enemy=self.remembered_contact(side)
                goal=recon.contacts(op,side)[0]['pos']
                before=deepcopy(op.credits)
                with patch.object(op,'command',wraps=op.command) as command:
                    self.assertEqual(ai.apply_side(op,side,'auto'),1)
                command.assert_called_once_with(side,scout,'investigate',goal)
                self.assertEqual(op.entities[scout].order,('investigate',goal))
                self.assertEqual(op.entities[holder].order,('hold',op.entities[holder].pos))
                self.assertEqual(op.credits,before)
                self.assertNotIn(enemy,op.visible(side))

    def test_hidden_move_or_death_stock_and_orders_cannot_change_decisions(self):
        first,holder,scout,enemy=self.remembered_contact()
        moved=deepcopy(first)
        moved.entities[enemy].pos=(23,0)
        moved.entities[enemy].hp=1
        moved.entities[enemy].ready=999
        moved.entities[enemy].order=('attack_move',(20,3))
        moved.credits['android']=9999
        moved.capture['android']=14
        gone=deepcopy(moved)
        del gone.entities[enemy]
        expected=first.view('human')
        records=recon.contacts(first,'human')
        for op in (first,moved,gone):
            self.assertEqual(op.view('human'),expected)
            self.assertEqual(recon.contacts(op,'human'),records)
        results=[]
        for op in (first,moved,gone):
            self.assertEqual(ai.apply(op,'auto'),1)
            results.append(op.view('human'))
            self.assertEqual(op.entities[scout].order,('investigate',(18,5)))
        self.assertEqual(results[0],results[1])
        self.assertEqual(results[0],results[2])

    def test_only_one_scout_is_assigned_and_existing_patrol_is_not_reissued(self):
        op,holder,first,_=self.remembered_contact()
        second=op._add('human','scout',(4,6))
        third=op._add('human','scout',(6,6))
        ai.apply(op,'auto')
        patrols=[e for e in op.entities.values() if e.side=='human' and e.order
                 and e.order[0]=='investigate']
        self.assertEqual(len(patrols),1)
        patrol=patrols[0]
        self.assertEqual(patrol.id,third)  # closest known route to (18, 5)
        op.traffic_wait[patrol.id]=4
        orders={uid:e.order for uid,e in op.entities.items()}
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto'),0)
            command.assert_not_called()
        self.assertEqual({uid:e.order for uid,e in op.entities.items()},orders)
        self.assertEqual(op.traffic_wait[patrol.id],4)
        self.assertNotEqual(op.entities[first].order[0],'investigate')
        self.assertNotEqual(op.entities[second].order[0],'investigate')

    def test_only_stationary_spares_are_reassigned_to_reconnaissance(self):
        for order in ('hold','move','attack_move','stop'):
            with self.subTest(order=order):
                op,_,scout,_=self.remembered_contact()
                target=(7,7) if order in ('move','attack_move') else None
                op.command('human',scout,order,target)
                ai.apply(op,'auto')
                self.assertEqual(op.entities[scout].order[0]=='investigate',order=='hold')

    def test_unguarded_capture_zone_takes_priority_over_reconnaissance(self):
        op,holder,scout,_=self.remembered_contact()
        del op.entities[holder]
        ai.apply(op,'auto')
        self.assertEqual(op.entities[scout].order[0],'attack_move')
        self.assertIn(op.entities[scout].order[1],layout.zone_cells(op))

    def test_the_only_scout_holding_the_zone_is_never_sent_on_patrol(self):
        op,holder,scout,_=self.remembered_contact()
        del op.entities[holder]
        op.entities[scout].pos=(10,11)
        op.command('human',scout,'hold',None)
        self.assertTrue(recon.contacts(op,'human'))
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto'),0)
            command.assert_not_called()
        self.assertEqual(op.entities[scout].order,('hold',(10,11)))

    def test_visible_threat_or_contested_point_replaces_patrol_with_normal_tactics(self):
        for pos in ((5,5),(13,12)):
            with self.subTest(pos=pos):
                op,holder,scout,_=self.remembered_contact()
                ai.apply(op,'auto')
                self.assertEqual(op.entities[scout].order[0],'investigate')
                threat=op._add('android','scout',pos)
                self.assertIn(threat,op.visible('human'))
                ai.apply(op,'auto')
                self.assertNotEqual(op.entities[scout].order[0],'investigate')
                self.assertTrue(layout.in_capture_zone(op,op.entities[holder].pos))
                self.assertIn(op.entities[scout].order[1],layout.zone_cells(op))

    def test_memory_ttl_boundary_is_respected_without_hidden_target_lookup(self):
        op,_,scout,enemy=self.remembered_contact()
        seen=op.recon_contacts['human'][enemy]['last_seen_tick']
        op.tick=seen+recon.MEMORY_TICKS
        self.assertEqual(recon.contacts(op,'human')[0]['age_ticks'],120)
        ai.apply(op,'auto')
        self.assertEqual(op.entities[scout].order,('investigate',(18,5)))
        op.tick+=1
        self.assertEqual(recon.contacts(op,'human'),[])
        ai.apply(op,'auto')
        self.assertNotEqual(op.entities[scout].order[0],'investigate')

    def test_unreachable_remembered_area_does_not_receive_an_order(self):
        op,_,scout,_=self.remembered_contact()
        # Public terrain makes the old area unreachable; the controller may
        # use this fact without probing the hidden enemy's actual position.
        op.blocked=frozenset((17,y) for y in range(op.size))
        ai.apply(op,'auto')
        self.assertEqual(op.entities[scout].order[0],'attack_move')
        self.assertIn(op.entities[scout].order[1],layout.zone_cells(op))

    def test_assist_preserves_explicit_orders_memory_and_wallet_without_purchases(self):
        op,_,scout,_=self.remembered_contact()
        op.command('human',scout,'investigate',(18,5))
        for kind,pos,target in (('stop',(4,6),None),('hold',(5,6),None),
                                ('attack_move',(6,6),(8,8))):
            uid=op._add('human','scout',pos)
            op.command('human',uid,kind,target)
        op.credits['human']=500
        state=deepcopy(op.__dict__)
        with patch.object(op,'command',wraps=op.command) as command, \
                patch.object(op,'build',wraps=op.build) as build, \
                patch.object(op,'train',wraps=op.train) as train, \
                patch.object(op,'repair',wraps=op.repair) as repair:
            self.assertEqual(ai.apply(op,'assist'),0)
            for call in (command,build,train,repair):call.assert_not_called()
        self.assertEqual(op.__dict__,state)

    def test_assist_does_not_start_a_recon_patrol_for_an_idle_scout(self):
        op,_,scout,_=self.remembered_contact()
        ai.apply(op,'assist')
        self.assertNotEqual(op.entities[scout].order[0],'investigate')
        self.assertEqual(op.credits['human'],0)

    def test_shared_budget_manual_mode_and_unsupported_ruleset_remain_enforced(self):
        op,holder,scout,_=self.remembered_contact()
        state=deepcopy(op.__dict__)
        self.assertEqual(ai.apply(op,'manual'),0)
        self.assertEqual(ai.apply(op,'auto',0),0)
        self.assertEqual(op.__dict__,state)
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto',1),1)
            command.assert_called_once_with('human',scout,'investigate',(18,5))
        # Ruleset 9 is explicitly supported by cycle023; 7 remains unavailable.
        for version in (7,10,True):
            with self.subTest(version=version):
                unsupported=deepcopy(op);unsupported.ruleset=version
                with self.assertRaises(ValueError):ai.apply(unsupported,'auto')
                with self.assertRaises(ValueError):ai.apply_side(unsupported,'human','auto')

    def test_actual_investigation_moves_then_reacquires_without_firing_at_a_ghost(self):
        op,_,scout,enemy=self.remembered_contact()
        initial=op.entities[scout].pos
        hp=op.entities[enemy].hp
        previous=initial
        reacquired=False
        for _ in range(10):
            ai.apply(op,'auto')
            self.assertEqual(op.entities[scout].order[0],'investigate')
            op.step()
            current=op.entities[scout].pos
            self.assertLessEqual(op._distance(previous,current),1)
            previous=current
            self.assertEqual(op.entities[enemy].hp,hp)
            if enemy in op.visible('human'):
                reacquired=True
                self.assertEqual(recon.contacts(op,'human'),[])
                self.assertEqual(op.recon_contacts['human'][enemy]['last_seen_tick'],op.tick)
                break
        self.assertTrue(reacquired)
        self.assertNotEqual(op.entities[scout].pos,initial)
        ai.apply(op,'auto')
        self.assertNotEqual(op.entities[scout].order[0],'investigate')


if __name__=='__main__':unittest.main()
