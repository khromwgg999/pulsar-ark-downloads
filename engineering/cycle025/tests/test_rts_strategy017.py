"""Paid production plans and real cargo continuity for both v3 controllers."""
from copy import deepcopy
import unittest

from pulsarark_lab.battle_state import encode,decode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import planetary_autopilot as ai


class CargoStrategyTests(unittest.TestCase):
    def economy(self,side='human',scout=True):
        op=Operation(ruleset=3)
        def pos(point):
            return point if side=='human' else (op.size-1-point[0],op.size-1-point[1])
        generator=op._add(side,'generator',pos((0,1)))
        refinery=op._add(side,'refinery',pos((1,0)))
        factory=op._add(side,'factory',pos((1,2)))
        miner=op._add(side,'harvester',pos((2,0)))
        fighter=op._add(side,'scout',pos((5,5))) if scout else None
        source=pos((3,0));op.deposits[source]=15
        op.tick=3
        op.credits[side]=40
        return op,generator,refinery,factory,miner,fighter,source

    def loaded(self,op,side,miner,amount=30,source=(3,3)):
        unit=op.entities[miner]
        op.command(side,miner,'harvest',source)
        op.deposits[source]-=amount
        op.logistics_totals[side]['extracted']+=amount
        unit.cargo=amount
        unit.cargo_state='returning'

    def test_plan_waits_at40_and_purchases_rover_after_real15_delivery(self):
        for side in ('human','android'):
            with self.subTest(side=side):
                op,_,_,factory,miner,_,source=self.economy(side)
                op.command(side,miner,'harvest',source)
                for _ in range(5):
                    ai.apply_side(op,side,'auto')
                    self.assertEqual(op.credits[side],40)
                    self.assertNotIn(factory,op.queues)
                    self.assertEqual(op.production_plans[side]['unit'],'rover')
                    op.step()
                self.assertEqual(op.logistics_totals[side]['delivered'],15)
                self.assertEqual(op.credits[side],55)
                ai.apply_side(op,side,'auto')
                self.assertEqual(op.queues[factory],[['rover',3]])
                self.assertEqual(op.credits[side],0)
                self.assertNotIn(side,op.production_plans)

    def test_paid_queue_counts_towards_composition(self):
        op,_,_,factory,_,_,_=self.economy(scout=False)
        op.credits['human']=70
        op.train('human',factory,'scout')
        self.assertEqual(op.credits['human'],40)
        ai.apply(op,'auto')
        self.assertEqual(op.queues[factory],[['scout',2]])
        self.assertEqual(op.production_plans['human']['unit'],'rover')
        self.assertEqual(op.credits['human'],40)

    def test_visible_armor_changes_goal_and_loss_of_vision_keeps_it(self):
        op,_,_,factory,_,_,_=self.economy()
        enemy=op._add('android','rover',(6,5))
        ai.apply(op,'auto')
        plan=deepcopy(op.production_plans['human'])
        self.assertEqual((plan['unit'],plan['reason']),('rover','counter_armor'))
        op.entities[enemy].pos=(20,20)
        self.assertNotIn(enemy,op.visible('human'))
        op.step();ai.apply(op,'auto')
        self.assertEqual(op.production_plans['human'],plan)
        self.assertNotIn(factory,op.queues)

    def test_hidden_enemies_wallet_and_queue_do_not_change_own_decisions(self):
        first,_,_,factory,_,_,_=self.economy()
        enemy=first._add('android','warden',(20,20))
        foreign_factory=first._add('android','factory',(21,20))
        other=decode(encode(first))
        other.entities[enemy].pos=(19,20)
        other.credits['android']=9999
        other.queues[foreign_factory]=[['rover',3]]
        other.capture['android']=14
        other.production_plans['android']={'unit':'warden','reason':'siege_support','since_tick':0}
        self.assertNotIn(enemy,first.visible('human'))
        self.assertNotIn(enemy,other.visible('human'))
        self.assertEqual(first.view('human'),other.view('human'))
        ai.apply(first,'auto');ai.apply(other,'auto')
        self.assertEqual(first.production_plans['human'],other.production_plans['human'])
        self.assertEqual(first.queues.get(factory),other.queues.get(factory))
        self.assertEqual(first.credits['human'],other.credits['human'])
        self.assertEqual(first.view('human'),other.view('human'))
        self.assertEqual(other.production_plans['android']['reason'],'siege_support')

    def test_assist_never_spends_changes_plan_or_overwrites_loaded_job(self):
        op,_,_,factory,miner,fighter,source=self.economy()
        self.loaded(op,'human',miner,5,source)
        op.command('human',fighter,'move',(7,6))
        idle=op._add('human','rover',(6,6))
        op.credits['human']=500
        op.production_plans['human']={'unit':'warden','reason':'siege_support','since_tick':1}
        plan=deepcopy(op.production_plans)
        before={uid:deepcopy(op.entities[uid].order) for uid in (miner,fighter)}
        self.assertEqual(ai.apply(op,'assist'),1)
        self.assertEqual(op.credits['human'],500)
        self.assertEqual(op.production_plans,plan)
        self.assertNotIn(factory,op.queues)
        self.assertEqual({uid:op.entities[uid].order for uid in before},before)
        self.assertIsNotNone(op.entities[idle].order)

    def test_loaded_depleted_source_finishes_return_instead_of_retargeting(self):
        op,_,refinery,_,miner,_,source=self.economy()
        self.loaded(op,'human',miner,15,source)
        initial=op.entities[miner].order
        for _ in range(2):
            ai.apply(op,'auto')
            self.assertEqual(op.entities[miner].order,initial)
            op.step()
        self.assertEqual(op.logistics_totals['human']['delivered'],15)
        self.assertEqual(op.entities[miner].cargo,0)
        self.assertEqual(op.credits['human'],55)
        self.assertIn(refinery,op.entities)

    def test_full_auto_returns_loaded_idle_miner_using_ordinary_command(self):
        op,_,refinery,_,miner,_,source=self.economy()
        self.loaded(op,'human',miner,10,source)
        op.command('human',miner,'move',op.entities[miner].pos)
        op.step()
        self.assertIsNone(op.entities[miner].order)
        self.assertEqual(op.entities[miner].cargo,10)
        ai.apply(op,'auto')
        self.assertEqual(op.entities[miner].order,('return',refinery))
        self.assertEqual(op.entities[miner].cargo,10)
        self.assertEqual(op.credits['human'],40)
        op.step();op.step()
        self.assertEqual(op.credits['human'],50)
        self.assertEqual(op.logistics_totals['human']['delivered'],10)

    def test_missing_refinery_is_rebuilt_before_army_and_loaded_job_resumes(self):
        op,_,refinery,factory,miner,_,_=self.economy()
        self.loaded(op,'human',miner)
        del op.entities[refinery]
        op.credits['human']=60
        op.step()
        self.assertEqual(op.entities[miner].cargo_state,'waiting_refinery')
        order=op.entities[miner].order
        ai.apply(op,'auto')
        self.assertEqual(op.credits['human'],0)
        self.assertNotIn(factory,op.queues)
        replacement=next(e for e in op.entities.values() if e.kind=='refinery' and e.side=='human')
        self.assertGreater(replacement.ready,op.tick)
        self.assertEqual(op.entities[miner].order,order)
        for _ in range(10):
            ai.apply(op,'auto');op.step()
            if op.logistics_totals['human']['delivered']:break
        self.assertEqual(op.logistics_totals['human']['delivered'],30)
        self.assertEqual(op.credits['human'],30)
        self.assertEqual(op.entities[miner].cargo,0)

    def test_recovery_reserve_survives_until_paid_replacement(self):
        op,_,_,factory,miner,_,_=self.economy()
        op.credits['human']=60
        op.entities[miner].hp=1
        enemy=op._add('android','scout',(3,0))
        op.command('android',enemy,'attack',miner)
        ai.apply(op,'auto')
        self.assertEqual(op.credits['human'],60)
        self.assertNotIn(factory,op.queues)
        op.step()
        self.assertNotIn(miner,op.entities)
        ai.apply(op,'auto')
        self.assertEqual(op.queues[factory],[['harvester',2]])
        self.assertEqual(op.credits['human'],25)
        ai.apply(op,'auto')
        self.assertEqual(op.queues[factory],[['harvester',2]])
        self.assertEqual(op.credits['human'],25)

    def test_repairs_cannot_consume_saved_unit_budget(self):
        for threatened,credits in ((False,40),(True,80)):
            with self.subTest(threatened=threatened):
                op,_,_,factory,miner,fighter,_=self.economy()
                op.credits['human']=credits
                op.entities[fighter].pos=(2,1)
                op.entities[fighter].hp=20
                if threatened:
                    op.entities[miner].hp=12
                    op._add('android','scout',(3,0))
                ai.apply(op,'auto')
                self.assertEqual(op.production_plans['human']['unit'],'rover')
                self.assertEqual(op.credits['human'],credits)
                self.assertEqual(op.entities[fighter].hp,20)
                self.assertEqual(op.entities[miner].repair_ready,0)
                self.assertNotIn(factory,op.queues)

    def test_power_recovery_can_add_generator_even_when_one_survives(self):
        op,_,_,factory,_,_,_=self.economy()
        for pos in ((2,2),(3,2)):
            extra=op._add('human','factory',pos);op.entities[extra].ready=0
        # 25 supply, 29 draw. All factories are complete and initially paused.
        self.assertFalse(op.powered('human'))
        op.credits['human']=40
        ai.apply(op,'auto')
        self.assertEqual(op.credits['human'],0)
        self.assertEqual(sum(e.kind=='generator' and e.side=='human' for e in op.entities.values()),2)
        self.assertNotIn(factory,op.queues)
        op.step();ai.apply(op,'auto');op.step()
        self.assertTrue(op.powered('human'))

    def test_budget_zero_noop_and_shared_limit_for_many_units(self):
        op,_,_,_,_,_,_=self.economy(scout=False)
        op.credits['human']=0
        # Leave corridors between units so more than sixteen valid orders
        # exist; a solid rectangle would legitimately trap its interior.
        for i in range(20):op._add('human','scout',(5+2*(i%5),5+2*(i//5)))
        op._add('android','rover',(10,5))
        before=encode(op)
        self.assertEqual(ai.apply(op,'auto',0),0)
        self.assertEqual(encode(op),before)
        self.assertEqual(ai.apply(op,'auto',16),16)
        self.assertEqual(sum(e.order is not None for e in op.entities.values() if e.side=='human'),16)
        self.assertEqual(op.credits['human'],0)

    def test_invalid_side_mode_budget_and_old_ruleset_rejected(self):
        op=Operation(ruleset=3)
        before=encode(op)
        for side,mode,budget in (('observer','auto',16),(False,'auto',16),('human','unknown',16),
                                 ('human','auto',True),('human','auto',17),('human','auto',-1)):
            with self.subTest(side=side,mode=mode,budget=budget),self.assertRaises(ValueError):
                ai.apply_side(op,side,mode,budget)
        self.assertEqual(ai.apply_side(op,'human','manual'),0)
        self.assertEqual(encode(op),before)
        with self.assertRaises(ValueError):ai.apply_side(Operation(ruleset=2),'android','auto')

    def test_plan_and_loaded_delivery_continue_identically_after_restore(self):
        op=Operation(ruleset=3)
        for _ in range(50):
            ai.apply(op,'auto');op.android_turn();op.step()
            if any(e.cargo>0 for e in op.entities.values()) and op.production_plans:break
        self.assertTrue(any(e.cargo>0 for e in op.entities.values()))
        self.assertTrue(op.production_plans)
        restored=decode(encode(op))
        for _ in range(25):
            if op.winner:break
            for battle in (op,restored):
                ai.apply(battle,'auto');battle.android_turn();battle.step()
            self.assertEqual(encode(op),encode(restored))


if __name__=='__main__':unittest.main()
