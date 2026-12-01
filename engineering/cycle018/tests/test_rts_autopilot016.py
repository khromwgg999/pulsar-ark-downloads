"""Autopilot decisions obey v2 counters/readiness without changing v1."""
import unittest
from pulsarark_lab.battle_state import encode,decode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import planetary_autopilot as ai


class CombinedArmsAutopilotTests(unittest.TestCase):
    def economy(self,ruleset=2):
        op=Operation(ruleset=ruleset)
        op._add('human','generator',(0,1))
        op._add('human','refinery',(1,0))
        factory=op._add('human','factory',(2,1))
        miner=op._add('human','harvester',(5,5))
        op.command('human',miner,'harvest',(3,3))
        op.tick=3
        return op,factory,miner

    def test_v2_reserves_actual_anti_light_damage_then_pays_replacement(self):
        op,factory,miner=self.economy()
        op.credits['human']=60
        enemy=op._add('android','scout',(6,5))
        op.entities[miner].hp=12  # Survives the old 8-damage shot, not v2's 14.
        op.command('android',enemy,'attack',miner)
        ai.apply(op,'auto')
        self.assertEqual(op.credits['human'],60)
        self.assertFalse(op.queues.get(factory))
        op.step()
        self.assertNotIn(miner,op.entities)
        ai.apply(op,'auto')
        self.assertEqual(op.queues[factory],[['harvester',2]])
        self.assertEqual(op.credits['human'],25)

    def test_v1_keeps_its_original_threat_estimate(self):
        op,factory,miner=self.economy(1)
        op.credits['human']=60
        op._add('android','scout',(6,5))
        op.entities[miner].hp=12
        ai.apply(op,'auto')
        self.assertEqual(op.queues[factory],[['rover',3]])
        self.assertEqual(op.credits['human'],5)

    def test_hidden_v2_threat_does_not_change_spending(self):
        first,factory,miner=self.economy()
        first.credits['human']=60
        first.entities[miner].hp=12
        # The siege vehicle is within weapon range but outside our miner's
        # sight and distant from every friendly base building.
        hidden=first._add('android','warden',(9,5))
        other=decode(encode(first))
        other.entities[hidden].pos=(20,20)
        self.assertNotIn(hidden,first.visible('human'))
        self.assertNotIn(hidden,other.visible('human'))
        ai.apply(first,'auto');ai.apply(other,'auto')
        self.assertEqual(first.queues,other.queues)
        self.assertEqual(first.credits,other.credits)
        self.assertEqual(first.queues[factory],[['rover',3]])

    def test_unfinished_factory_preserves_cash_then_builds_at_normal_price(self):
        op,factory,_=self.economy()
        op.entities[factory].ready=op.tick+2
        op.credits['human']=80
        ai.apply(op,'auto')
        self.assertEqual(op.credits['human'],80)
        self.assertNotIn(factory,op.queues)
        op.step();ai.apply(op,'auto')
        self.assertEqual(op.credits['human'],80)
        self.assertNotIn(factory,op.queues)
        op.step();ai.apply(op,'auto')
        self.assertEqual(op.queues[factory],[['warden',4]])
        self.assertEqual(op.credits['human'],0)

    def test_assist_v2_preserves_order_and_spends_no_credit(self):
        op,factory,miner=self.economy()
        op.entities[factory].ready=op.tick+3
        op.credits['human']=500
        controlled=op._add('human','scout',(5,6))
        idle=op._add('human','rover',(6,6))
        op.command('human',controlled,'move',(8,8))
        original=op.entities[controlled].order
        ai.apply(op,'assist')
        self.assertEqual(op.credits['human'],500)
        self.assertEqual(op.entities[controlled].order,original)
        self.assertEqual(op.entities[miner].order,('harvest',(3,3)))
        self.assertIsNotNone(op.entities[idle].order)
        self.assertNotIn(factory,op.queues)

    def test_building_prerequisite_is_not_skipped_while_generator_completes(self):
        op=Operation(ruleset=2)
        ai.apply(op,'auto',1)
        self.assertEqual([e.kind for e in op.entities.values() if e.side=='human'],['hq','generator'])
        credits=op.credits['human']
        self.assertEqual(ai.apply(op,'auto',1),0)
        op.step()
        self.assertEqual(ai.apply(op,'auto',1),0)
        self.assertEqual(op.credits['human'],credits)
        op.step()
        self.assertEqual(ai.apply(op,'auto',1),1)
        self.assertEqual(op.credits['human'],credits-60)
        self.assertTrue(any(e.kind=='refinery' and e.side=='human' for e in op.entities.values()))

    def test_unfinished_builder_does_not_mask_legal_completed_expansion_site(self):
        op=Operation(ruleset=2)
        op.tick=5;op.credits['human']=100
        completed=op._add('human','generator',(8,1));op.entities[completed].ready=0
        pending=op._add('human','generator',(3,1));op.entities[pending].ready=20
        # A trusted terrain/placement fixture: the old planner would prefer
        # (3,0), adjacent only to an unfinished building, reject that cell and
        # never try the legal cells around the completed remote generator.
        op.blocked=frozenset(((0,1),(1,0),(2,1),(1,2)))
        self.assertEqual(ai.apply(op,'auto',1),1)
        refinery=next(e for e in op.entities.values() if e.kind=='refinery')
        self.assertLessEqual(op._distance(refinery.pos,op.entities[completed].pos),2)
        self.assertGreater(op._distance(refinery.pos,op.entities[pending].pos),2)
        self.assertEqual(op.credits['human'],40)

    def test_v2_auto_checkpoint_keeps_same_economic_progress(self):
        op=Operation(ruleset=2)
        ai.apply(op,'auto');op.step()
        restored=decode(encode(op))
        for _ in range(15):
            self.assertEqual(ai.apply(op,'auto'),ai.apply(restored,'auto'))
            op.android_turn();restored.android_turn()
            op.step();restored.step()
            self.assertEqual(encode(op),encode(restored))


class CenterContestTests(unittest.TestCase):
    def battle(self,ruleset=2,blocked=()):
        op=Operation(ruleset=ruleset,blocked=blocked)
        op.credits['human']=0
        unit=op._add('human','scout',(12,9))
        enemy=op._add('android','scout',(12,11))
        op.command('human',unit,'attack',enemy)
        return op,unit,enemy

    def test_auto_contests_visible_center_then_resumes_combat(self):
        for counter in (0,11):
            with self.subTest(counter=counter):
                op,unit,enemy=self.battle()
                op.capture['android']=counter
                # The standing enemy is in capture range; the attacker starts
                # in weapon range but outside capture. Position alone triggers
                # the same response, without reading the opponent's counter.
                for _ in range(4):
                    ai.apply(op,'auto',1)
                    self.assertEqual(op.entities[unit].order[0],'move')
                    op.step()
                self.assertLessEqual(op._distance(op.entities[unit].pos,op.objective),1)
                self.assertEqual(op.capture['android'],0)
                self.assertIsNone(op.winner)
                self.assertEqual(ai.apply(op,'auto',1),1)
                self.assertEqual(op.entities[unit].order,('attack',enemy))
                op.step()
                self.assertEqual(op.entities[enemy].hp,46)

    def test_unreachable_or_occupied_center_keeps_normal_attack(self):
        for scenario in ('unreachable','occupied'):
            with self.subTest(scenario=scenario):
                blocked=((11,9),(13,9),(12,8),(12,10)) if scenario=='unreachable' else ()
                op,unit,enemy=self.battle(blocked=blocked)
                if scenario=='occupied':
                    for pos in ((12,12),(11,12),(13,12),(12,13)):
                        op._add('android','harvester',pos)
                self.assertEqual(ai.apply(op,'auto',1),0)
                self.assertEqual(op.entities[unit].order,('attack',enemy))
                op.step()
                self.assertEqual(op.entities[enemy].hp,46)

    def test_hidden_center_enemy_and_counter_do_not_change_orders(self):
        first=Operation(ruleset=2)
        first.credits['human']=0
        unit=first._add('human','scout',(4,4))
        visible=first._add('android','scout',(5,4))
        hidden=first._add('android','scout',first.objective)
        first.command('human',unit,'attack',visible)
        other=decode(encode(first))
        other.entities[hidden].pos=(20,20)
        first.capture['android']=14
        self.assertNotIn(hidden,first.visible('human'))
        self.assertNotIn(hidden,other.visible('human'))
        self.assertEqual(first.view('human'),other.view('human'))
        self.assertEqual(ai.apply(first,'auto'),ai.apply(other,'auto'))
        self.assertEqual(first.entities[unit].order,('attack',visible))
        self.assertEqual(first.entities[unit].order,other.entities[unit].order)
        self.assertEqual(first.view('human'),other.view('human'))

    def test_assist_and_v1_preserve_existing_attack(self):
        for ruleset,mode in ((2,'assist'),(1,'auto')):
            with self.subTest(ruleset=ruleset,mode=mode):
                op,unit,enemy=self.battle(ruleset)
                self.assertEqual(ai.apply(op,mode,1),0)
                self.assertEqual(op.entities[unit].order,('attack',enemy))
                self.assertEqual(op.credits['human'],0)

    def test_contest_obeys_budget_and_reserves_distinct_cells(self):
        op,first,enemy=self.battle()
        second=op._add('human','scout',(11,9))
        op.command('human',second,'attack',enemy)
        before=encode(op)
        self.assertEqual(ai.apply(op,'auto',0),0)
        self.assertEqual(encode(op),before)
        self.assertEqual(ai.apply(op,'auto',1),1)
        self.assertEqual(op.entities[first].order[0],'move')
        self.assertEqual(op.entities[second].order,('attack',enemy))
        self.assertEqual(ai.apply(op,'auto',1),1)
        self.assertEqual(op.entities[second].order[0],'move')
        self.assertNotEqual(op.entities[first].order[1],op.entities[second].order[1])
        self.assertEqual(op.credits['human'],0)


if __name__=='__main__':unittest.main()
