"""Deployment-relative v6 AI decisions, paid openings and immutable v5 paths."""
from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch

from pulsarark_lab import planetary_autopilot as ai, planetary_layout as layout
from pulsarark_lab import planetary_spatial as spatial
from pulsarark_lab.battle_state import encode
from pulsarark_lab.planetary_operations import Operation, UNITS, BUILDINGS
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab.rts_strategy import _build_cells


def swap_seats(op):
    """Explicit test fixture: exchange ownership, not map geometry or stats."""
    flip={'human':'android','android':'human'}
    entities={}
    for entity in op.entities.values():
        entity.side=flip[entity.side]
        entity.id=entity.side+'-'+entity.id.split('-',1)[1]
        entities[entity.id]=entity
    op.entities=entities
    op.starts={flip[side]:pos for side,pos in op.starts.items()}


def physical_state(op):
    """Ignore names/serials, retain actual geometry, orders and economy."""
    seats={side:('nw' if pos[0]<op.size//2 else 'se') for side,pos in op.starts.items()}
    def entity_ref(uid):
        entity=op.entities[uid]
        return seats[entity.side],entity.kind,entity.pos
    def order(value):
        if value is None:return None
        kind,target=value
        return kind,entity_ref(target) if isinstance(target,str) and target in op.entities else target
    return {
        'entities':sorted((seats[e.side],e.kind,e.pos,e.hp,e.ready,order(e.order),
                           e.cargo,e.cargo_state,e.unload_remaining)
                          for e in op.entities.values()),
        'queues':sorted((entity_ref(uid),queue) for uid,queue in op.queues.items()),
        'rallies':sorted((entity_ref(uid),pos) for uid,pos in op.rally_points.items()),
        'traffic':sorted((entity_ref(uid),age) for uid,age in op.traffic_wait.items()),
        'credits':{seats[side]:value for side,value in op.credits.items()},
        'logistics':{seats[side]:value for side,value in op.logistics_totals.items()},
        'plans':{seats[side]:value for side,value in op.production_plans.items()},
        'ore':sorted(op.deposits.items()),
    }


class DeploymentStrategy020Tests(unittest.TestCase):
    def paid_base(self):
        op=Operation(ruleset=6)
        for kind,pos,ticks in (('generator',(0,1),2),('refinery',(0,3),3),
                               ('factory',(2,4),4)):
            op.build('human',kind,pos)
            for _ in range(ticks):op.step()
        self.assertEqual(op.credits['human'],75)
        factory=next(e.id for e in op.entities.values() if e.side=='human' and e.kind=='factory')
        return op,factory

    def test_actual_paid_openings_have_mirrored_buildings_rallies_and_delivery_ticks(self):
        for kind in ('rocky','ice'):
            with self.subTest(kind=kind):
                op=operation_for('auto014-'+kind+'-0',kind,ruleset=6)
                deliveries={side:[] for side in op.starts};prior={side:0 for side in op.starts}
                for _ in range(48):
                    for side in ('human','android'):self.assertLessEqual(ai.apply_side(op,side,'auto'),16)
                    op.step()
                    for side in op.starts:
                        current=op.logistics_totals[side]['delivered']
                        if current!=prior[side]:deliveries[side].append((op.tick,current));prior[side]=current
                    if op.tick==10:
                        def base(side):
                            return sorted((e.kind,layout.local_key(op,side,e.pos,e.kind),e.ready)
                                          for e in op.entities.values() if e.side==side and e.kind in BUILDINGS)
                        self.assertEqual(base('human'),base('android'))
                        self.assertEqual(len(base('human')),4)
                        rallies={side:[layout.local_key(op,side,pos) for uid,pos in op.rally_points.items()
                                       if op.entities[uid].side==side] for side in op.starts}
                        self.assertEqual(rallies['human'],rallies['android'])
                        self.assertEqual(len(rallies['human']),1)
                    if op.winner is not None:break
                self.assertGreaterEqual(len(deliveries['human']),2)
                self.assertEqual(deliveries['human'],deliveries['android'])

    def test_owner_names_birth_serials_and_controller_order_do_not_change_opening(self):
        states=[]
        for swapped,reverse in ((False,False),(False,True),(True,False),(True,True)):
            op=operation_for('auto014-rocky-0','rocky',ruleset=6)
            if swapped:swap_seats(op)
            history=[]
            for _ in range(21):
                history.append(deepcopy(physical_state(op)))
                for side in (('android','human') if reverse else ('human','android')):
                    ai.apply_side(op,side,'auto')
                op.step()
            states.append(history)
        for history in states[1:]:self.assertEqual(states[0],history)

    def test_candidate_footprints_mirror_on_even_and_odd_maps(self):
        for size in (24,25):
            op=Operation(size=size,ruleset=6)
            for side in ('human','android'):ai.apply_side(op,side,'auto')
            op.step();op.step()
            for kind in ('refinery','factory'):
                choices={side:_build_cells(op,side,op.visible(side),kind) for side in op.starts}
                self.assertTrue(choices['human'])
                self.assertEqual([layout.local_key(op,'human',pos,kind) for pos in choices['human']],
                                 [layout.local_key(op,'android',pos,kind) for pos in choices['android']])

    def test_geometry_not_serial_selects_first_unit_under_small_budget(self):
        first=Operation(ruleset=6)
        one=first._add('human','scout',(7,5));two=first._add('human','scout',(5,7))
        other=deepcopy(first)
        # Reversing only the identities must not change which physical unit
        # receives the one affordable command. All unit stats are retained.
        a,b=other.entities.pop(one),other.entities.pop(two)
        a.id,b.id=two,one;other.entities[a.id]=a;other.entities[b.id]=b
        for op in (first,other):
            self.assertEqual(ai.apply(op,'assist',1),1)
            commanded=[e.pos for e in op.entities.values() if e.kind in UNITS and e.order]
            self.assertEqual(commanded,[(5,7)])

    def test_hidden_buildings_orders_resources_and_waits_do_not_change_decisions(self):
        first=Operation(ruleset=6)
        hidden=first._add('android','factory',(16,14))
        mover=first._add('android','scout',(19,16))
        other=deepcopy(first);other.entities[hidden].pos=(14,16)
        other.entities[mover].pos=(17,18);other.entities[mover].order=('move',(16,18))
        other.traffic_wait[mover]=7;other.credits['android']=9999
        other.queues[hidden]=[['warden',4]];other.rally_points[hidden]=(17,12)
        other.production_plans['android']={'unit':'warden','reason':'siege_support','since_tick':0}
        for op in (first,other):
            self.assertNotIn(hidden,op.visible('human'));self.assertNotIn(mover,op.visible('human'))
        self.assertEqual(first.view('human'),other.view('human'))
        self.assertEqual(_build_cells(first,'human',first.visible('human'),'generator'),
                         _build_cells(other,'human',other.visible('human'),'generator'))
        self.assertEqual(ai.apply(first,'auto'),ai.apply(other,'auto'))
        self.assertEqual(first.view('human'),other.view('human'))

    def test_rally_and_purchase_use_the_same_ordinary_budget(self):
        op,factory=self.paid_base()
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto',1),1)
            self.assertEqual(op.queues[factory],[['harvester',2]])
            self.assertEqual(op.credits['human'],40);command.assert_not_called()
            self.assertEqual(ai.apply(op,'auto',1),1)
            command.assert_called_once()
            self.assertEqual(command.call_args.args[:3],('human',factory,'rally'))
            self.assertEqual(ai.apply(op,'auto',1),0)
            self.assertEqual(command.call_count,1)

    def test_preexisting_factory_rally_is_not_reset(self):
        op,factory=self.paid_base();op.credits['human']=0
        op.command('human',factory,'rally',(8,4))
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto'),0);command.assert_not_called()
        self.assertEqual(op.rally_points[factory],(8,4))
        self.assertEqual(op.credits['human'],0)

    def test_assist_preserves_explicit_orders_and_wait_age_without_spending(self):
        op,factory=self.paid_base()
        units=[op._add('human',kind,pos) for kind,pos in
               (('scout',(7,6)),('rover',(8,6)),('scout',(9,6)),('harvester',(2,3)))]
        for uid,kind,target in ((units[0],'stop',None),(units[1],'hold',None),
                                (units[2],'attack_move',(10,11))):op.command('human',uid,kind,target)
        op.traffic_wait[units[2]]=4
        miner=op.entities[units[3]];miner.cargo=10;op.deposits[(3,3)]-=10
        op.logistics_totals['human']['extracted']=10
        refinery=next(e.id for e in op.entities.values() if e.side=='human' and e.kind=='refinery')
        op.command('human',miner.id,'return',refinery)
        before=encode(op)
        self.assertEqual(ai.apply(op,'assist'),0)
        self.assertEqual(encode(op),before)
        self.assertNotIn(factory,op.rally_points)

    def test_auto_retains_congestion_wait_when_friendly_convoy_can_advance(self):
        op=Operation(ruleset=6);op.credits['human']=0;op.tick=3
        rear=op._add('human','scout',(7,11));front=op._add('human','scout',(8,11))
        for uid,goal,age in ((rear,(10,11),3),(front,(11,11),2)):
            op.entities[uid].ready=op.tick
            op.command('human',uid,'attack_move',goal);op.traffic_wait[uid]=age
        orders={uid:e.order for uid,e in op.entities.items()};waiting=deepcopy(op.traffic_wait)
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto'),0);command.assert_not_called()
        self.assertEqual({uid:e.order for uid,e in op.entities.items()},orders)
        self.assertEqual(op.traffic_wait,waiting)

    def test_outer_capture_cells_are_held_and_contested(self):
        for cell in ((10,11),(11,10),(13,12),(12,13)):
            op=Operation(ruleset=6);op.credits['human']=0
            unit=op._add('human','warden',cell)
            self.assertTrue(layout.in_capture_zone(op,cell))
            ai.apply(op,'auto')
            self.assertEqual(op.entities[unit].order,('hold',cell))
        op=Operation(ruleset=6);op.credits['human']=0
        unit=op._add('human','scout',(7,11));enemy=op._add('android','scout',(10,11))
        self.assertIn(enemy,op.visible('human'))
        ai.apply(op,'auto')
        self.assertEqual(op.entities[unit].order[0],'move')
        self.assertTrue(layout.in_capture_zone(op,op.entities[unit].order[1]))

    def test_equal_distance_deposits_follow_physical_deployment(self):
        choices=[]
        for side in ('human','android'):
            op=Operation(ruleset=6)
            pos=(5,5) if side=='human' else layout.mirror(op.size,(5,5))
            unit=op._add(side,'harvester',pos)
            sources=((4,6),(6,4))
            if side=='android':sources=tuple(layout.mirror(op.size,p) for p in sources)
            op.deposits={p:30 for p in sources}
            self.assertEqual(ai.apply_side(op,side,'assist'),1)
            choices.append(layout.local_key(op,side,op.entities[unit].order[1]))
        self.assertEqual(choices,[(4,6),(4,6)])

    def test_contested_wide_zone_closes_weapon_gap_and_fires_inside_zone(self):
        for kind in ('scout','rover'):
            with self.subTest(kind=kind):
                op=Operation(ruleset=6);op.credits={side:0 for side in op.starts}
                ids=[op._add('human',kind,(10,12)),op._add('android',kind,(13,11))]
                self.assertGreater(op._distance(op.entities[ids[0]].pos,op.entities[ids[1]].pos),UNITS[kind][2])
                saw_damage=False;saw_move=False
                for _ in range(10):
                    before={uid:op.entities[uid].pos for uid in ids if uid in op.entities}
                    for side in ('human','android'):ai.apply_side(op,side,'auto')
                    for uid in ids:
                        if uid in op.entities and op.entities[uid].order[0]=='move':
                            target=op.entities[uid].order[1]
                            self.assertIn(target,layout.zone_cells(op))
                            self.assertEqual(op._distance(op.entities[uid].pos,target),1)
                            saw_move=True
                    op.step()
                    for uid in ids:
                        if uid not in op.entities:saw_damage=True;continue
                        unit=op.entities[uid]
                        self.assertTrue(layout.in_capture_zone(op,unit.pos))
                        self.assertLessEqual(op._distance(before[uid],unit.pos),1)
                        saw_damage|=unit.hp<UNITS[kind][1]
                    if any(uid not in op.entities for uid in ids):break
                self.assertTrue(saw_move);self.assertTrue(saw_damage)

    def test_in_zone_step_keeps_wait_and_cooldown_when_a_moving_friend_temporarily_blocks_it(self):
        op=Operation(ruleset=6);op.credits['human']=0;op.tick=5
        unit=op._add('human','rover',(10,12))
        friend=op._add('human','harvester',(11,12))
        enemy=op._add('android','rover',(13,11))
        op.entities[unit].ready=20;op.entities[friend].ready=20
        op.command('human',unit,'move',(11,12));op.command('human',friend,'move',(12,12))
        op.traffic_wait[unit]=3
        with patch.object(op,'command',wraps=op.command) as command:
            self.assertEqual(ai.apply(op,'auto'),0);command.assert_not_called()
        self.assertEqual(op.entities[unit].order,('move',(11,12)))
        self.assertEqual(op.traffic_wait[unit],3);self.assertEqual(op.entities[unit].ready,20)
        # A visible enemy already in weapon range causes Hold even when the
        # weapon is cooling, instead of oscillating between approach orders.
        op.entities[enemy].pos=(12,12)
        ai.apply(op,'auto')
        self.assertEqual(op.entities[unit].order,('hold',(10,12)))
        self.assertEqual(op.entities[unit].ready,20)

    def test_in_zone_approach_never_uses_an_available_outside_detour(self):
        from pulsarark_lab.planetary_tactics import visible_distances
        op=Operation(ruleset=6);op.credits['human']=0
        unit=op._add('human','rover',(10,11))
        for pos in ((10,12),(11,11)):
            blocker=op._add('human','scout',pos);op.command('human',blocker,'hold',None)
        op._add('android','rover',(13,12))
        # The ordinary global planner can reach the far zone through outside
        # cells. The holder must remain inside rather than take that detour.
        self.assertIn((12,11),visible_distances(op,op.entities[unit],op.visible('human')))
        self.assertEqual(ai.apply(op,'auto',1),1)
        self.assertEqual(op.entities[unit].order,('hold',(10,11)))

    def test_outside_decoy_does_not_pull_a_holder_out_of_the_zone(self):
        op=Operation(ruleset=6);op.credits['human']=0
        unit=op._add('human','rover',(10,12))
        decoy=op._add('android','scout',(6,12))
        op.command('android',decoy,'stop',None)
        self.assertIn(decoy,op.visible('human'))
        self.assertFalse(layout.in_capture_zone(op,op.entities[decoy].pos))
        for _ in range(3):
            ai.apply(op,'auto');op.step()
            self.assertEqual(op.entities[unit].pos,(10,12))
            self.assertEqual(op.entities[unit].order,('hold',(10,12)))

    def test_manual_zero_budget_invalid_inputs_and_cap_remain_enforced(self):
        op=Operation(ruleset=6);before=encode(op)
        self.assertEqual(ai.apply(op,'manual'),0)
        self.assertEqual(ai.apply_side(op,'android','auto',0),0)
        for side,mode,budget in (('observer','auto',16),('human','bad',16),
                                 ('human','auto',True),('human','auto',17)):
            with self.subTest(side=side,mode=mode,budget=budget),self.assertRaises(ValueError):
                ai.apply_side(op,side,mode,budget)
        self.assertEqual(encode(op),before)
        for x in range(4,12,2):
            for y in range(4,14,2):op._add('human','harvester',(x,y))
        self.assertEqual(ai.apply(op,'assist'),16)
        self.assertEqual(sum(e.order is not None for e in op.entities.values()),16)

    def test_published_v5_checkpoints_and_both_views_stay_exact(self):
        # Independently captured from immutable cycle019, before editing any
        # v6 AI file: 65 checkpoints plus both public views per biome.
        expected={'rocky':'6b0f8b6a9ad95e00cc24ece037e55e88d5560f6aa8dc171d5802cbe5dfdbf578',
                  'ice':'1430b8b82ff2f075d2f6ccbce29b80bcedea556791b6b2219046f297b8605445'}
        for kind,digest in expected.items():
            op=operation_for('auto014-'+kind+'-0',kind,ruleset=5);states=[]
            for _ in range(65):
                states.append([encode(op),op.view('human'),op.view('android')])
                if op.winner is not None:break
                ai.apply(op,'auto');op.android_turn();op.step()
            result=json.dumps(states,sort_keys=True,separators=(',',':'))
            self.assertEqual(len(states),65)
            self.assertEqual(hashlib.sha256(result.encode()).hexdigest(),digest)


if __name__=='__main__':unittest.main()
