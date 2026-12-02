"""Known-footprint base planning, normal rally commands and legacy trajectories."""
from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch

from pulsarark_lab import planetary_autopilot as ai, planetary_spatial as spatial
from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_operations import Operation, UNITS
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab.rts_strategy import _build_cells


class BaseStrategy019Tests(unittest.TestCase):
    def paid_base(self):
        op=Operation(ruleset=5)
        for kind,pos,ticks in (('generator',(0,1),2),('refinery',(0,3),3),
                               ('factory',(2,4),4)):
            op.build('human',kind,pos)
            for _ in range(ticks):op.step()
        self.assertEqual(op.credits['human'],75)
        factory=next(e.id for e in op.entities.values()
                     if e.side=='human' and e.kind=='factory')
        return op,factory

    def test_paid_auto_builds_working_bases_and_delivers_on_both_biomes(self):
        for kind in ('rocky','ice'):
            with self.subTest(kind=kind):
                op=operation_for('auto014-'+kind+'-0',kind,ruleset=5)
                total_ore=sum(op.deposits.values())
                for _ in range(100):
                    if op.winner is not None:break
                    for side in ('human','android'):
                        self.assertLessEqual(ai.apply_side(op,side,'auto'),16)
                    op.step()
                    cells=[]
                    for entity in op.entities.values():cells.extend(spatial.cells(op,entity))
                    self.assertEqual(len(cells),len(set(cells)))
                    self.assertTrue(all(op._inside(cell) and cell not in op.blocked for cell in cells))
                    for side in ('human','android'):
                        values=op.logistics_totals[side]
                        held=sum(e.cargo for e in op.entities.values() if e.side==side)
                        self.assertEqual(values['extracted'],values['delivered']+values['lost']+held)
                        self.assertGreaterEqual(op.credits[side],0)
                    self.assertEqual(sum(op.deposits.values())+
                                     sum(v['extracted'] for v in op.logistics_totals.values()),total_ore)
                for side in ('human','android'):
                    buildings={e.kind for e in op.entities.values() if e.side==side}
                    self.assertTrue({'hq','generator','refinery','factory'}.issubset(buildings))
                    self.assertGreater(op.logistics_totals[side]['delivered'],0)
                    self.assertTrue(any(e.side==side and e.id in op.rally_points
                                        for e in op.entities.values() if e.kind=='factory'))

    def test_ai_rejects_a_legal_footprint_that_seals_the_only_external_corridor(self):
        wall={(5,y) for y in range(24) if y not in (3,4)}
        op=Operation(ruleset=5,blocked=wall)
        generator=op._add('human','generator',(3,2));op.tick=2
        self.assertTrue(spatial.buildable(op,'human','factory',(4,3),known=True))
        candidates=_build_cells(op,'human',op.visible('human'),'factory')
        self.assertNotIn((4,3),candidates)
        self.assertTrue(candidates)
        self.assertIn(generator,op.entities)

    def test_candidates_respect_whole_footprints_and_keep_deposits_clear(self):
        op=Operation(ruleset=5)
        op._add('human','generator',(0,1));op.tick=2
        for kind in ('refinery','factory'):
            candidates=_build_cells(op,'human',op.visible('human'),kind)
            self.assertTrue(candidates)
            for pos in candidates:
                self.assertTrue(spatial.buildable(op,'human',kind,pos,known=True))
                cells=spatial.footprint(op,kind,pos)
                self.assertFalse(set(cells)&set(op.deposits))
                self.assertNotIn(op.objective,cells)

    def test_hidden_buildings_and_enemy_plans_do_not_change_base_decisions(self):
        first=Operation(ruleset=5)
        hidden=first._add('android','factory',(16,14))
        other=deepcopy(first);other.entities[hidden].pos=(14,16)
        other.credits['android']=9999;other.queues[hidden]=[['warden',4]]
        other.rally_points[hidden]=(17,12)
        other.production_plans['android']={'unit':'warden','reason':'siege_support','since_tick':0}
        for op in (first,other):self.assertNotIn(hidden,op.visible('human'))
        self.assertEqual(first.view('human'),other.view('human'))
        self.assertEqual(_build_cells(first,'human',first.visible('human'),'generator'),
                         _build_cells(other,'human',other.visible('human'),'generator'))
        self.assertEqual(ai.apply(first,'auto'),ai.apply(other,'auto'))
        self.assertEqual(first.view('human'),other.view('human'))

    def test_rally_is_an_ordinary_command_and_shares_the_purchase_budget(self):
        op,factory=self.paid_base()
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto',1),1)
            self.assertEqual(op.credits['human'],40)
            self.assertEqual(op.queues[factory],[['harvester',2]])
            self.assertNotIn(factory,op.rally_points)
            command.assert_not_called()
            self.assertEqual(ai.apply(op,'auto',1),1)
            command.assert_called_once()
            self.assertEqual(command.call_args.args[:3],('human',factory,'rally'))
        rally=op.rally_points[factory]
        self.assertNotIn(rally,spatial.known_occupied(op,'human'))
        self.assertTrue(2<=spatial.distance(op,op.entities[factory],rally)<=3)
        self.assertEqual(op.credits['human'],40)
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto',1),0)
            command.assert_not_called()

    def test_auto_keeps_a_preexisting_factory_rally(self):
        op,factory=self.paid_base()
        op.command('human',factory,'rally',(8,4))
        op.credits['human']=0
        with patch.object(op,'command',wraps=op.command) as command:
            ai.apply(op,'auto')
            self.assertFalse(any(call.args[2]=='rally' for call in command.call_args_list))
        self.assertEqual(op.rally_points[factory],(8,4))

    def test_assist_keeps_the_newborn_rally_order_and_spends_nothing(self):
        op,factory=self.paid_base()
        op.command('human',factory,'rally',(7,4))
        op.train('human',factory,'scout')
        op.step();op.step()
        scout=next(e for e in op.entities.values() if e.side=='human' and e.kind=='scout')
        self.assertEqual(scout.order,('attack_move',(7,4)))
        before=encode(op)
        self.assertEqual(ai.apply(op,'assist'),0)
        self.assertEqual(encode(op),before)
        self.assertEqual(op.credits['human'],45)

    def test_assist_preserves_stop_hold_and_returning_loaded_jobs(self):
        op,factory=self.paid_base()
        units=[op._add('human',kind,pos) for kind,pos in
               (('scout',(7,6)),('rover',(8,6)),('harvester',(2,3)))]
        refinery=next(e.id for e in op.entities.values() if e.side=='human' and e.kind=='refinery')
        op.command('human',units[0],'stop',None)
        op.command('human',units[1],'hold',None)
        miner=op.entities[units[2]];miner.cargo=10
        op.deposits[(3,3)]-=10;op.logistics_totals['human']['extracted']=10
        op.command('human',miner.id,'return',refinery)
        before=encode(op)
        self.assertEqual(ai.apply(op,'assist'),0)
        self.assertEqual(encode(op),before)
        self.assertNotIn(factory,op.rally_points)

    def test_loaded_assistance_can_use_a_refinery_far_edge(self):
        op=Operation(ruleset=5,blocked={(7,5),(8,6),(7,7)})
        refinery=op._add('human','refinery',(5,5))
        miner=op._add('human','harvester',(7,6));op.tick=2
        op.entities[miner].cargo=10;op.deposits[(3,3)]-=10
        op.logistics_totals['human']['extracted']=10
        self.assertEqual(ai.apply(op,'assist'),1)
        self.assertEqual(op.entities[miner].order,('return',refinery))

    def test_idle_assistance_uses_visible_enemy_footprint_for_firing_reach(self):
        op=Operation(ruleset=5,blocked={(8,6),(10,6),(9,5),(9,7)})
        shooter=op._add('human','warden',(9,6))
        enemy=op._add('android','factory',(5,5));op.tick=2
        self.assertIn(enemy,op.visible('human'))
        self.assertEqual(ai.apply(op,'assist'),1)
        self.assertEqual(op.entities[shooter].order,('attack',enemy))

    def test_v5_objective_guard_keeps_the_v4_hold_policy(self):
        op=Operation(ruleset=5);op.credits['human']=0
        unit=op._add('human','warden',op.objective)
        self.assertEqual(ai.apply(op,'auto'),1)
        self.assertEqual(op.entities[unit].order,('hold',op.objective))
        self.assertEqual(ai.apply(op,'auto'),0)

    def test_manual_zero_budget_and_invalid_inputs_do_not_mutate_state(self):
        op=Operation(ruleset=5);before=encode(op)
        self.assertEqual(ai.apply(op,'manual'),0)
        self.assertEqual(ai.apply_side(op,'android','auto',0),0)
        for side,mode,budget in (('observer','auto',16),('human','bad',16),
                                 ('human','auto',True),('human','auto',17)):
            with self.subTest(side=side,mode=mode,budget=budget),self.assertRaises(ValueError):
                ai.apply_side(op,side,mode,budget)
        self.assertEqual(encode(op),before)

    def test_published_v1_to_v4_histories_and_both_views_stay_exact(self):
        # Generated independently from the immutable, verified cycle018 packet.
        expected={1:'ec7f774b1fde61f5f3c8d3c64ee8b7c7751fc6e4a2b5d02f013b63b198f06ae1',
                  2:'5440de740b82f3bf4bab090dd20ba1f2ef0a31d0766b2bb768296df31c4292e7',
                  3:'df820326dd3d102af968dc39bbdebf66bf518ddbe676bf6c49822287be7bd2d9',
                  4:'79590e82c97dbc344b1206b41436246e6010f7f368a194fa24befb5c4d2ceee2'}
        for version,digest in expected.items():
            with self.subTest(version=version):
                op=operation_for('auto014-rocky-0','rocky',ruleset=version);states=[]
                for _ in range(41):
                    states.append([encode(op),op.view('human'),op.view('android')])
                    if op.winner is not None:break
                    ai.apply(op,'auto');op.android_turn();op.step()
                result=json.dumps(states,sort_keys=True,separators=(',',':'))
                self.assertEqual(len(states),41)
                self.assertEqual(hashlib.sha256(result.encode()).hexdigest(),digest)


if __name__=='__main__':unittest.main()
