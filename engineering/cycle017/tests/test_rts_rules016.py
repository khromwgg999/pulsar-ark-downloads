"""Opt-in combined-arms rules, build prerequisites and ready-state economy."""
import copy
import unittest

from pulsarark_lab.planetary_operations import Operation, UNITS, BUILDINGS
from pulsarark_lab import rts_rules, planetary_autopilot, tactical_groups


class RTSRulesTests(unittest.TestCase):
    def make(self, ruleset=2):
        op=Operation(ruleset=ruleset)
        op.credits['human']=2000
        return op

    @staticmethod
    def advance(op,n):
        for _ in range(n):op.step()

    def economy(self,op):
        generator=op.build('human','generator',(1,2));self.advance(op,2)
        refinery=op.build('human','refinery',(2,1));self.advance(op,3)
        factory=op.build('human','factory',(2,2));self.advance(op,4)
        return generator,refinery,factory

    def shot(self,attacker,target,ruleset=2):
        op=self.make(ruleset)
        first=op._add('human',attacker,(3,4))
        second=op._add('android',target,(4,4))
        before=op.entities[second].hp
        op.command('human',first,'attack',second)
        op.step()
        return before-op.entities[second].hp

    def test_version_is_explicit_and_strict(self):
        self.assertEqual(Operation().ruleset,1)
        for invalid in (True,False,0,4,2.0,'2',None):
            with self.subTest(invalid=invalid),self.assertRaisesRegex(ValueError,'ruleset'):
                Operation(ruleset=invalid)

    def test_legacy_flat_damage_and_immediate_economy_are_unchanged(self):
        for target in ('scout','rover','generator'):
            self.assertEqual(self.shot('warden',target,1),26)
        op=self.make(1)
        generator=op.build('human','generator',(1,2))
        self.assertGreater(op.entities[generator].ready,op.tick)
        self.assertEqual(op.energy('human'),(25,0))
        self.assertNotIn('ruleset',op.view('human'))
        # The legacy prototype allowed the first factory without a refinery.
        factory=op.build('human','factory',(2,1))
        op.train('human',factory,'scout')
        self.assertEqual(op.queues[factory],[['scout',2]])

    def test_roles_change_real_shot_damage(self):
        self.assertEqual([self.shot('scout',kind) for kind in ('scout','rover','generator')],[14,4,2])
        self.assertEqual([self.shot('rover',kind) for kind in ('scout','rover','generator')],[13,27,13])
        self.assertEqual([self.shot('warden',kind) for kind in ('scout','rover','generator')],[13,19,45])

    def test_human_and_android_share_counter_rules(self):
        op=self.make()
        h=op._add('human','rover',(4,4));a=op._add('android','rover',(5,4))
        op.command('human',h,'attack',a);op.command('android',a,'attack',h)
        op.step()
        self.assertEqual(op.entities[h].hp,120-27)
        self.assertEqual(op.entities[a].hp,120-27)

    def test_civilian_cannot_attack_and_unknown_catalogue_rejected(self):
        op=self.make()
        h=op._add('human','harvester',(4,4));a=op._add('android','scout',(5,4))
        with self.assertRaisesRegex(ValueError,'target'):op.command('human',h,'attack',a)
        self.assertEqual(rts_rules.damage('harvester','scout'),0)
        for attacker,target in (('hq','scout'),('scout','unknown'),([], 'scout'),('scout',{})):
            with self.assertRaises(ValueError):rts_rules.damage(attacker,target)

    def test_prerequisite_chain_requires_completed_buildings(self):
        op=self.make();credits=op.credits['human']
        for kind in ('refinery','factory'):
            with self.assertRaisesRegex(ValueError,'prerequisite'):op.build('human',kind,(2,1))
        self.assertEqual(op.credits['human'],credits)
        generator=op.build('human','generator',(1,2))
        self.assertEqual(op.entities[generator].ready,2)
        self.assertEqual(op.energy('human'),(10,0))
        op.step()
        with self.assertRaisesRegex(ValueError,'prerequisite'):op.build('human','refinery',(2,1))
        op.step()
        self.assertEqual(op.energy('human'),(25,0))
        refinery=op.build('human','refinery',(2,1))
        self.assertEqual(op.entities[refinery].ready,5)
        with self.assertRaisesRegex(ValueError,'prerequisite'):op.build('human','factory',(2,2))
        self.advance(op,3)
        factory=op.build('human','factory',(2,2))
        self.assertEqual(op.entities[factory].ready,9)
        self.assertEqual(op.energy('human'),(25,5))
        self.advance(op,4)
        self.assertEqual(op.energy('human'),(25,13))

    def test_unfinished_building_cannot_extend_build_radius(self):
        op=self.make()
        op.build('human','generator',(3,1))
        with self.assertRaisesRegex(ValueError,'radius'):op.build('human','generator',(5,1))
        self.advance(op,2)
        self.assertIn(op.build('human','generator',(5,1)),op.entities)

    def test_refinery_does_not_mine_before_completion(self):
        op=self.make()
        op.build('human','generator',(1,2));self.advance(op,2)
        refinery=op.build('human','refinery',(2,1))
        miner=op._add('human','harvester',(3,2))
        op.command('human',miner,'harvest',(3,3))
        credits=op.credits['human'];deposit=op.deposits[(3,3)]
        self.advance(op,2)
        self.assertEqual(op.credits['human'],credits)
        self.assertEqual(op.deposits[(3,3)],deposit)
        op.step()
        self.assertEqual(op.entities[refinery].ready,op.tick)
        self.assertEqual(op.credits['human'],credits+5)
        self.assertEqual(op.deposits[(3,3)],deposit-5)

    def test_factory_cannot_accept_queue_until_finished(self):
        op=self.make()
        op.build('human','generator',(1,2));self.advance(op,2)
        op.build('human','refinery',(2,1));self.advance(op,3)
        factory=op.build('human','factory',(2,2))
        credits=op.credits['human']
        with self.assertRaisesRegex(ValueError,'production'):op.train('human',factory,'scout')
        self.assertEqual(op.credits['human'],credits)
        self.assertNotIn(factory,op.queues)
        self.advance(op,4);op.train('human',factory,'scout')
        self.assertEqual(op.credits['human'],credits-30)
        self.advance(op,2)
        scouts=[e for e in op.entities.values() if e.kind=='scout']
        self.assertEqual(len(scouts),1)

    def test_rejected_v2_purchase_does_not_create_empty_queue(self):
        op=self.make();_,_,factory=self.economy(op)
        op.credits['human']=0
        before=op.view('human')
        with self.assertRaisesRegex(ValueError,'budget'):op.train('human',factory,'scout')
        self.assertEqual(op.view('human'),before)
        self.assertNotIn(factory,op.queues)

    def test_power_loss_pauses_paid_queue_and_new_generator_resumes(self):
        op=self.make();generator,_,factory=self.economy(op)
        op.train('human',factory,'warden')
        remaining=copy.deepcopy(op.queues[factory]);credits=op.credits['human']
        del op.entities[generator]
        self.assertFalse(op.powered('human'))
        self.advance(op,3)
        self.assertEqual(op.queues[factory],remaining)
        self.assertEqual(op.credits['human'],credits)
        replacement=op.build('human','generator',(1,2))
        op.step()
        self.assertGreater(op.entities[replacement].ready,op.tick)
        self.assertEqual(op.queues[factory],remaining)
        op.step()
        self.assertEqual(op.queues[factory][0][1],remaining[0][1]-1)

    def test_destroyed_prerequisite_pauses_existing_factory(self):
        op=self.make();_,refinery,factory=self.economy(op)
        op.train('human',factory,'rover');before=copy.deepcopy(op.queues[factory])
        del op.entities[refinery]
        self.assertTrue(op.powered('human'))
        op.step()
        self.assertEqual(op.queues[factory],before)
        with self.assertRaisesRegex(ValueError,'production'):op.train('human',factory,'scout')

    def test_catalogue_reports_costs_roles_unlock_and_queue_status(self):
        op=self.make();initial=op.catalogue('human')
        buildings={e['id']:e for e in initial['buildings']}
        self.assertTrue(buildings['generator']['available'])
        self.assertEqual(buildings['refinery']['disabled_reasons'],['requires:generator'])
        self.assertEqual(buildings['factory']['construction_ticks'],4)
        _,_,factory=self.economy(op)
        catalog=op.catalogue('human');units={e['id']:e for e in catalog['units']}
        self.assertEqual(units['rover']['damage_by_armor']['armored'],27)
        self.assertEqual(units['warden']['role'],'siege')
        self.assertTrue(all(e['available'] for e in units.values()))
        for _ in range(4):op.train('human',factory,'scout')
        self.assertIn('production_queues_full',op.catalogue('human')['units'][0]['reasons'])
        op.credits['human']=0
        self.assertIn('insufficient_credits',op.catalogue('human')['units'][0]['reasons'])

    def test_view_scope_excludes_hidden_queues_and_menu_is_not_opponent_sensor(self):
        op=self.make();_,_,factory=self.economy(op)
        op.train('human',factory,'scout')
        before=op.view('human')
        hidden=op._add('android','factory',(20,20));op.queues[hidden]=[['warden',4]]
        # The public catalogue cannot leak global capacity via hidden entities.
        for i in range(260):op._add('android','scout',(20,21))
        after=op.view('human')
        self.assertEqual(after['catalogue'],before['catalogue'])
        self.assertEqual(after['queues'],{factory:[['scout',2]]})
        self.assertNotIn(hidden,[e['id'] for e in after['entities']])
        after['queues'][factory][0][1]=999
        self.assertEqual(op.queues[factory][0][1],2)

    def test_v2_autopilot_android_and_groups_use_ordinary_commands(self):
        op=Operation(ruleset=2)
        for _ in range(80):
            if op.winner:break
            planetary_autopilot.apply(op,'auto')
            op.android_turn();op.step()
        self.assertGreater(op.tick,9)
        self.assertGreaterEqual(op.credits['human'],0)
        self.assertGreaterEqual(op.credits['android'],0)
        self.assertTrue(any(e.kind=='factory' and e.side=='human' for e in op.entities.values()))
        # The group API retains the same IDs/selection contract.
        other=Operation(ruleset=2)
        ids=[other._add('human','scout',(3,4)),other._add('human','rover',(4,4))]
        self.assertEqual(tactical_groups.apply(other,'human',ids,'move',(6,6)),2)
        self.assertNotEqual(other.entities[ids[0]].order[1],other.entities[ids[1]].order[1])


if __name__=='__main__':unittest.main()
