"""Physical cargo conservation, delivery interruptions and scoped telemetry."""
import copy
import unittest

from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import planetary_logistics as logistics


class CargoEconomyTests(unittest.TestCase):
    def make(self, *, refinery=True, ruleset=3):
        op=Operation(ruleset=ruleset)
        ref=self.built(op,'human','refinery',(2,1)) if refinery else None
        uid=op._add('human','harvester',(3,2))
        op.command('human',uid,'harvest',(3,3))
        return op,op.entities[uid],ref

    @staticmethod
    def built(op,side,kind,pos):
        uid=op._add(side,kind,pos)
        op.entities[uid].ready=op.tick
        return uid

    def conserved(self,op):
        for side,totals in op.logistics_totals.items():
            cargo=sum(e.cargo for e in op.entities.values() if e.side==side)
            self.assertEqual(totals['extracted'],totals['delivered']+totals['lost']+cargo)
            self.assertTrue(all(0<=e.cargo<=logistics.CAPACITY for e in op.entities.values()))

    def advance(self,op,steps):
        for _ in range(steps):
            op.step();self.conserved(op)

    def until(self,op,predicate,limit=140):
        for _ in range(limit):
            if predicate():return
            op.step();self.conserved(op)
        self.fail('cargo scenario did not reach its expected observable state')

    def load(self,op,miner):
        self.until(op,lambda:miner.cargo==logistics.CAPACITY)

    def test_extraction_carries_ore_then_movement_and_two_unload_ticks_sell_it(self):
        op,miner,ref=self.make();credits=op.credits['human']
        initial_ore=sum(op.deposits.values())
        self.advance(op,1)
        self.assertEqual(miner.cargo,5)
        self.assertEqual(op.deposits[(3,3)],175)
        self.assertEqual(op.credits['human'],credits)
        self.load(op,miner)
        self.assertEqual(miner.cargo_state,'returning')
        self.assertEqual(op.credits['human'],credits)
        before=miner.pos;self.advance(op,1)
        self.assertEqual(op._distance(before,miner.pos),1)
        self.assertEqual(op._distance(miner.pos,op.entities[ref].pos),1)
        self.assertEqual(op.credits['human'],credits)
        self.advance(op,1)
        self.assertEqual((miner.cargo_state,miner.unload_remaining),('unloading',1))
        self.assertEqual(op.credits['human'],credits)
        self.advance(op,1)
        self.assertEqual(op.credits['human'],credits+30)
        self.assertEqual(miner.cargo,0)
        self.assertEqual(miner.order,('harvest',(3,3)))
        self.assertEqual(op.logistics_totals['human'],{'extracted':30,'delivered':30,'lost':0})
        self.assertEqual(sum(op.deposits.values())+op.logistics_totals['human']['extracted'],initial_ore)

    def test_repeated_trip_finishes_finite_source_without_duplicate_income(self):
        op,miner,_=self.make();credits=op.credits['human']
        self.until(op,lambda:op.deposits[(3,3)]==0 and miner.cargo==0)
        self.assertEqual(op.credits['human'],credits+180)
        self.assertEqual(op.logistics_totals['human'],{'extracted':180,'delivered':180,'lost':0})
        self.assertIsNone(miner.order)
        self.assertEqual(miner.cargo_state,'idle')
        self.advance(op,12)
        self.assertEqual(op.credits['human'],credits+180)

    def test_depleted_source_returns_partial_load(self):
        op,miner,_=self.make();op.deposits[(3,3)]=7
        credits=op.credits['human']
        self.advance(op,2)
        self.assertEqual(miner.cargo,7)
        self.assertEqual(op.credits['human'],credits)
        self.until(op,lambda:miner.order is None)
        self.assertEqual(op.credits['human'],credits+7)
        self.assertEqual(op.logistics_totals['human']['delivered'],7)

    def test_manual_partial_return_resumes_the_original_harvest_job(self):
        op,miner,ref=self.make();credits=op.credits['human']
        self.advance(op,1)
        op.command('human',miner.id,'return',ref)
        self.assertEqual(miner.order,('return',ref))
        self.assertEqual(miner.harvest_target,(3,3))
        self.until(op,lambda:op.logistics_totals['human']['delivered']==5)
        self.assertEqual(op.credits['human'],credits+5)
        self.assertEqual(miner.order,('harvest',(3,3)))
        self.assertEqual(miner.cargo,0)
        self.until(op,lambda:miner.cargo>0)
        self.assertEqual(op.deposits[(3,3)],170)

    def test_manual_move_interrupts_unloading_without_dropping_cargo(self):
        op,miner,ref=self.make();credits=op.credits['human']
        self.until(op,lambda:miner.cargo_state=='unloading')
        self.assertEqual(miner.unload_remaining,1)
        op.command('human',miner.id,'move',(5,2))
        self.assertEqual(miner.cargo,30)
        self.assertEqual(miner.unload_remaining,0)
        self.assertIsNone(miner.harvest_target)
        self.assertIsNone(miner.delivery_target)
        self.until(op,lambda:miner.order is None)
        self.assertEqual(op.credits['human'],credits)
        self.advance(op,3)
        self.assertEqual(miner.cargo,30)
        op.command('human',miner.id,'return',ref)
        self.until(op,lambda:miner.cargo_state=='unloading')
        self.assertEqual(miner.unload_remaining,1)
        self.assertEqual(op.credits['human'],credits)
        self.advance(op,1)
        self.assertEqual(op.credits['human'],credits+30)
        self.assertIsNone(miner.order)

    def test_power_failure_pauses_unload_and_recovery_credits_only_once(self):
        op,miner,_=self.make();credits=op.credits['human']
        gen=self.built(op,'human','generator',(1,2))
        self.built(op,'human','factory',(4,1))
        self.until(op,lambda:miner.cargo_state=='unloading')
        del op.entities[gen]
        self.assertFalse(op.powered('human'))
        self.advance(op,4)
        self.assertEqual((miner.cargo,miner.unload_remaining,miner.cargo_state),(30,1,'waiting_power'))
        self.assertEqual(op.credits['human'],credits)
        replacement=op.build('human','generator',(1,2))
        self.advance(op,1)
        self.assertGreater(op.entities[replacement].ready,op.tick)
        self.assertEqual(miner.unload_remaining,1)
        self.advance(op,1)
        self.assertEqual(op.credits['human'],credits-40+30)
        self.assertEqual(op.logistics_totals['human']['delivered'],30)
        self.assertEqual(miner.cargo,0)

    def test_mining_waits_with_full_cargo_until_a_refinery_is_completed(self):
        op,miner,_=self.make(refinery=False);credits=op.credits['human']
        self.load(op,miner);self.advance(op,3)
        self.assertEqual(miner.cargo_state,'waiting_refinery')
        self.assertEqual(op.credits['human'],credits)
        self.assertEqual(op.deposits[(3,3)],150)
        op.build('human','generator',(1,2));self.advance(op,2)
        ref=op.build('human','refinery',(2,1));self.advance(op,2)
        self.assertGreater(op.entities[ref].ready,op.tick)
        self.assertEqual(miner.cargo_state,'waiting_refinery')
        self.assertEqual(miner.cargo,30)
        self.until(op,lambda:op.logistics_totals['human']['delivered']==30)
        self.assertEqual(op.credits['human'],credits-100+30)

    def test_destroyed_destination_reroutes_by_walking_to_another_owned_refinery(self):
        op,miner,ref=self.make();credits=op.credits['human']
        other=self.built(op,'human','refinery',(7,2))
        self.load(op,miner);self.advance(op,1)
        self.assertEqual(miner.delivery_target,ref)
        op.entities[ref].hp=1
        attacker=op._add('android','rover',(2,0))
        op.command('android',attacker,'attack',ref)
        old_pos=miner.pos;self.advance(op,1)
        self.assertNotIn(ref,op.entities)
        self.assertEqual(miner.delivery_target,other)
        self.assertLessEqual(op._distance(old_pos,miner.pos),1)
        self.assertEqual(op.credits['human'],credits)
        self.until(op,lambda:op.logistics_totals['human']['delivered']==30)
        self.assertEqual(op.credits['human'],credits+30)

    def test_usable_delivery_target_does_not_flip_when_a_closer_refinery_appears(self):
        op,miner,_=self.make(refinery=False)
        far=self.built(op,'human','refinery',(8,3))
        self.load(op,miner);self.advance(op,1)
        self.assertEqual(miner.delivery_target,far)
        self.built(op,'human','refinery',(2,2))
        self.advance(op,1)
        self.assertEqual(miner.delivery_target,far)

    def test_occupied_refinery_approaches_wait_then_resume_when_a_unit_moves(self):
        op,miner,ref=self.make();credits=op.credits['human']
        for pos in ((2,0),(3,1)):self.built(op,'human','scout',pos)
        blocker=self.built(op,'human','scout',(2,2))
        self.load(op,miner);self.advance(op,3)
        self.assertEqual(miner.cargo_state,'waiting_route')
        self.assertEqual(miner.cargo,30)
        self.assertEqual(op.credits['human'],credits)
        op.command('human',blocker,'move',(1,2))
        self.until(op,lambda:op.logistics_totals['human']['delivered']==30)
        self.assertEqual(op.credits['human'],credits+30)
        self.assertEqual(op.entities[ref].kind,'refinery')

    def test_blocked_destination_can_switch_to_a_reachable_refinery(self):
        op,miner,ref=self.make();self.load(op,miner)
        op.command('human',miner.id,'return',ref)
        for pos in ((2,0),(3,1),(2,2)):self.built(op,'human','scout',pos)
        other=self.built(op,'human','refinery',(7,2))
        self.advance(op,1)
        self.assertEqual(miner.delivery_target,other)
        self.assertEqual(miner.cargo_state,'returning')

    def test_no_known_deposit_route_means_no_remote_extraction(self):
        op,miner,_=self.make();credits=op.credits['human']
        # Occupy every extraction cell, including the deposit itself. The
        # carrier starts outside this group and cannot harvest through it.
        op.command('human',miner.id,'move',(5,2));self.until(op,lambda:miner.order is None)
        for pos in ((3,2),(2,3),(4,3),(3,4),(3,3)):
            self.built(op,'human','scout',pos)
        op.command('human',miner.id,'harvest',(3,3));self.advance(op,3)
        self.assertEqual(miner.cargo_state,'waiting_route')
        self.assertEqual(miner.cargo,0)
        self.assertEqual(op.deposits[(3,3)],180)
        self.assertEqual(op.credits['human'],credits)

    def test_invalid_returns_do_not_mutate_cargo_or_existing_order(self):
        op,miner,ref=self.make();self.advance(op,1)
        enemy=self.built(op,'android','refinery',(5,5))
        incomplete=op._add('human','refinery',(6,6))
        scout=self.built(op,'human','scout',(4,4))
        before=copy.deepcopy((op.entities,op.credits,op.logistics_totals))
        for unit,target in ((miner.id,enemy),(miner.id,incomplete),(miner.id,'missing'),
                            (miner.id,scout),(miner.id,[]),(scout,ref)):
            with self.subTest(unit=unit,target=target),self.assertRaises(ValueError):
                op.command('human',unit,'return',target)
            self.assertEqual((op.entities,op.credits,op.logistics_totals),before)
        empty=op._add('human','harvester',(4,5))
        with self.assertRaises(ValueError):op.command('human',empty,'return',ref)

    def test_destroying_loaded_carrier_loses_ore_without_a_credit_or_refund(self):
        op,miner,_=self.make();self.load(op,miner)
        credits=op.credits['human'];miner.hp=13
        attacker=op._add('android','rover',(4,2))
        op.command('android',attacker,'attack',miner.id)
        self.advance(op,1)
        self.assertNotIn(miner.id,op.entities)
        self.assertEqual(op.credits['human'],credits)
        self.assertEqual(op.logistics_totals['human'],{'extracted':30,'delivered':0,'lost':30})
        self.advance(op,4)
        self.assertEqual(op.logistics_totals['human']['lost'],30)

    def test_destruction_during_unload_cannot_credit_destroyed_cargo(self):
        op,miner,_=self.make();credits=op.credits['human']
        self.until(op,lambda:miner.cargo_state=='unloading')
        miner.hp=13
        attacker=op._add('android','rover',(4,1))
        op.command('android',attacker,'attack',miner.id)
        self.advance(op,1)
        self.assertNotIn(miner.id,op.entities)
        self.assertEqual(op.credits['human'],credits)
        self.assertEqual(op.logistics_totals['human']['lost'],30)
        self.assertEqual(op.logistics_totals['human']['delivered'],0)

    def test_both_sides_use_the_same_delivery_rules(self):
        op,miner,_=self.make()
        self.built(op,'android','refinery',(21,22))
        other=op._add('android','harvester',(20,21))
        op.command('android',other,'harvest',(20,20))
        self.advance(op,12)
        self.assertEqual(op.credits['human'],op.credits['android'])
        self.assertEqual(op.logistics_totals['human'],op.logistics_totals['android'])
        self.assertEqual(miner.cargo,op.entities[other].cargo)
        self.assertEqual(op.logistics_totals['human']['delivered'],30)

    def test_shared_finite_source_cannot_be_overdrawn_by_two_carriers(self):
        op=Operation(ruleset=3);op.deposits[(4,4)]=7
        self.built(op,'human','refinery',(2,3))
        self.built(op,'android','refinery',(7,4))
        h=op._add('human','harvester',(4,3));a=op._add('android','harvester',(5,4))
        op.command('human',h,'harvest',(4,4));op.command('android',a,'harvest',(4,4))
        self.advance(op,1)
        self.assertEqual(op.deposits[(4,4)],0)
        self.assertEqual(op.entities[h].cargo+op.entities[a].cargo,7)
        self.advance(op,30)
        self.assertEqual(sum(t['delivered'] for t in op.logistics_totals.values()),7)
        self.assertEqual(sum(op.credits.values()),520+7)

    def test_view_cargo_totals_and_plan_are_owned_and_defensively_copied(self):
        op,miner,_=self.make();self.advance(op,1)
        enemy=op._add('android','harvester',(4,3))
        op.entities[enemy].cargo=17
        op.entities[enemy].harvest_target=(20,20)
        op.logistics_totals['android']['extracted']=17
        op.production_plans={'human':{'unit':'rover','reason':'armor','since_tick':1},
                             'android':{'unit':'warden','reason':'secret','since_tick':1}}
        view=op.view('human')
        own=next(e for e in view['entities'] if e['id']==miner.id)
        foe=next(e for e in view['entities'] if e['id']==enemy)
        self.assertNotIn('cargo',foe)
        self.assertEqual(own['cargo']['amount'],5)
        self.assertEqual(view['logistics'],{'extracted':5,'delivered':0,'lost':0})
        self.assertEqual(view['production_plan']['unit'],'rover')
        self.assertEqual(view['catalogue']['logistics'],logistics.catalogue())
        view['logistics']['extracted']=900
        view['production_plan']['unit']='warden'
        own['cargo']['amount']=900
        self.assertEqual(op.logistics_totals['human']['extracted'],5)
        self.assertEqual(op.production_plans['human']['unit'],'rover')
        self.assertEqual(miner.cargo,5)

    def test_old_rules_still_mint_at_deposit_and_have_no_cargo_view(self):
        for version in (1,2):
            op,miner,ref=self.make(ruleset=version)
            before=op.credits['human'];op.step()
            self.assertEqual(op.credits['human'],before+5)
            self.assertEqual(miner.cargo,0)
            view=op.view('human')
            self.assertNotIn('logistics',view)
            self.assertNotIn('production_plan',view)
            self.assertTrue(all('cargo' not in e for e in view['entities']))
            self.assertNotIn('logistics',op.catalogue('human'))
            with self.assertRaises(ValueError):op.command('human',miner.id,'return',ref)


if __name__=='__main__':unittest.main()
