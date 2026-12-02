"""V5 base geometry, refinery service and rally persistence boundaries."""
import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import planetary_spatial, tactical_groups
from tools.frontier_demo import FrontierDemoSession


def paid_base(op):
    ids={}
    for kind,pos,duration in (('generator',(0,1),2),('refinery',(0,3),3),('factory',(3,0),4)):
        ids[kind]=op.build('human',kind,pos)
        for _ in range(duration):op.step()
    return ids


def service_fixture():
    """Trusted carriers isolate a partially completed FIFO, not a paid match."""
    op=Operation(ruleset=5);ids=paid_base(op)
    op.command('human',ids['factory'],'rally',(6,3))
    miners=[]
    for pos,amount in (((2,3),10),((2,4),15)):
        uid=op._add('human','harvester',pos);unit=op.entities[uid]
        unit.ready=op.tick;unit.cargo=amount
        op.deposits[(3,3)]-=amount;op.logistics_totals['human']['extracted']+=amount
        op.command('human',uid,'return',ids['refinery']);miners.append(uid)
    op.step()
    return op,ids,miners


class BaseCheckpoint019Tests(unittest.TestCase):
    def test_fifo_and_rally_resume_mid_unload_without_reordering_or_double_credit(self):
        op,ids,miners=service_fixture()
        self.assertEqual(op.refinery_queues,{ids['refinery']:miners})
        self.assertEqual([op.entities[u].unload_remaining for u in miners],[1,0])
        saved=encode(op);restored=decode(saved)
        self.assertEqual(encode(restored),saved)
        self.assertEqual(restored.rally_points,{ids['factory']:(6,3)})
        restored.refinery_queues[ids['refinery']].reverse()
        self.assertEqual(op.refinery_queues[ids['refinery']],miners)
        restored=decode(saved);credits=op.credits['human']
        delivered=[]
        for _ in range(6):
            op.step();restored.step()
            self.assertEqual(encode(op),encode(restored))
            delivered.append(op.logistics_totals['human']['delivered'])
            self.assertEqual(encode(decode(encode(op))),encode(op))
        self.assertEqual(delivered,[10,10,25,25,25,25])
        self.assertEqual(op.credits['human'],credits+25)
        self.assertFalse(op.refinery_queues)

    def test_power_pause_preserves_the_head_and_progress_through_reload(self):
        op,ids,miners=service_fixture()
        del op.entities[ids['generator']]
        op.step()
        self.assertEqual(op.entities[miners[0]].cargo_state,'waiting_power')
        self.assertEqual(op.entities[miners[0]].unload_remaining,1)
        restored=decode(encode(op))
        for current in (op,restored):current.build('human','generator',(0,1))
        for _ in range(5):
            op.step();restored.step()
            self.assertEqual(encode(op),encode(restored))
        self.assertEqual(op.logistics_totals['human']['delivered'],25)

    def test_malformed_service_membership_is_rejected_instead_of_repaired(self):
        op,ids,miners=service_fixture();good=json.loads(encode(op));refinery=ids['refinery']
        queues=[None,[],{refinery:[]},{refinery:[miners[0],miners[0]]},
                {refinery:['missing']},{'missing':miners},{ids['factory']:miners},
                {refinery:[miners[1],miners[0]]},{}]
        for queue in queues:
            bad=copy.deepcopy(good);bad['refinery_queues']=queue
            with self.subTest(queue=queue),self.assertRaises(ValueError):decode(json.dumps(bad))
        for field,value in (('side','android'),('cargo',0),('pos',[9,9]),
                            ('delivery_target',None),('order',['stop',None])):
            bad=copy.deepcopy(good)
            next(e for e in bad['entities'] if e['id']==miners[1])[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):decode(json.dumps(bad))

    def test_v5_footprints_cannot_overlap_leave_the_map_or_cover_terrain(self):
        op=Operation(ruleset=5);ids=paid_base(op);good=json.loads(encode(op))
        for position in ([1,1],[23,5],[2,3],[12,12]):
            bad=copy.deepcopy(good)
            next(e for e in bad['entities'] if e['id']==ids['factory'])['pos']=position
            with self.subTest(position=position),self.assertRaises(ValueError):decode(json.dumps(bad))
        bad=copy.deepcopy(good);bad['blocked'].append([5,1])
        with self.assertRaises(ValueError):decode(json.dumps(bad))
        bad=copy.deepcopy(good);bad['entities'].append(copy.deepcopy(bad['entities'][0]))
        with self.assertRaises(ValueError):decode(json.dumps(bad))

    def test_rally_validation_preserves_a_later_occupied_destination(self):
        op=Operation(ruleset=5);ids=paid_base(op)
        op.command('human',ids['factory'],'rally',(6,3))
        # A legitimate later occupant does not erase an earlier future-unit policy.
        op._add('human','scout',(6,3))
        self.assertEqual(decode(encode(op)).rally_points[ids['factory']],(6,3))
        good=json.loads(encode(op))
        for rally in (None,[],{'human-1':[6,3]},{'missing':[6,3]},
                      {ids['factory']:[True,3]},{ids['factory']:[24,3]},
                      {ids['factory']:None}):
            bad=copy.deepcopy(good);bad['rally_points']=rally
            with self.subTest(rally=rally),self.assertRaises(ValueError):decode(json.dumps(bad))

    def test_legacy_checkpoints_reject_v5_state_and_keep_their_formats(self):
        for version in (1,2,3,4):
            op=Operation(ruleset=version);good=json.loads(encode(op))
            self.assertNotIn('rally_points',good);self.assertNotIn('refinery_queues',good)
            for key in ('rally_points','refinery_queues'):
                bad=copy.deepcopy(good);bad[key]={}
                with self.subTest(version=version,key=key),self.assertRaises(ValueError):decode(json.dumps(bad))
            if version>=3:
                uid=op._add('human','harvester',(3,2));bad=json.loads(encode(op))
                next(e for e in bad['entities'] if e['id']==uid)['cargo_state']='waiting_queue'
                with self.assertRaises(ValueError):decode(json.dumps(bad))


class SpatialGroupAndExit019Tests(unittest.TestCase):
    def test_group_path_blocks_every_building_cell_before_any_order_changes(self):
        op=Operation(ruleset=5);paid_base(op)
        units=[op._add('human','scout',(4,5)),op._add('human','rover',(5,5))]
        before=encode(op)
        for target in ((4,0),(5,1)):
            with self.assertRaises(ValueError):tactical_groups.apply(op,'human',units,'attack_move',target)
            self.assertEqual(encode(op),before)
        tactical_groups.apply(op,'human',units,'attack_move',(6,1))
        goals={op.entities[uid].order[1] for uid in units}
        self.assertEqual(len(goals),2)
        restored=decode(encode(op))
        for _ in range(16):
            op.step();restored.step();self.assertEqual(encode(op),encode(restored))
            cells=[cell for e in op.entities.values() for cell in planetary_spatial.cells(op,e)]
            self.assertEqual(len(cells),len(set(cells)))

    def test_group_stop_frees_service_positions_and_preserves_loaded_cargo(self):
        op,ids,miners=service_fixture()
        tactical_groups.apply(op,'human',miners,'stop',None)
        self.assertFalse(op.refinery_queues)
        self.assertEqual([op.entities[u].cargo for u in miners],[10,15])
        self.assertTrue(all(op.entities[u].unload_remaining==0 for u in miners))
        restored=decode(encode(op))
        for _ in range(3):op.step();restored.step()
        self.assertEqual(encode(restored),encode(op));self.assertEqual(op.logistics_totals['human']['delivered'],0)

    def test_completed_blocked_production_survives_reload_then_releases_once(self):
        op=Operation(ruleset=5);ids=paid_base(op);factory=ids['factory']
        op.command('human',factory,'rally',(8,4));op.train('human',factory,'scout')
        blockers=[]
        for cell in planetary_spatial.factory_exit_cells(op,op.entities[factory]):
            uid=op._add('human','harvester',cell);op.command('human',uid,'stop',None);blockers.append(uid)
        for _ in range(3):op.step()
        self.assertEqual(op.queues[factory],[['scout',0]])
        public=next(e for e in op.view('human')['entities'] if e['id']==factory)
        self.assertTrue(public['production_state']['blocked_exit'])
        restored=decode(encode(op));count=len(op.entities)
        moving=next(uid for uid in blockers if op.entities[uid].pos==(6,1))
        for current in (op,restored):current.command('human',moving,'move',(8,1))
        for _ in range(5):
            op.step();restored.step();self.assertEqual(encode(op),encode(restored))
        self.assertEqual(len(op.entities),count+1)
        self.assertEqual(op.queues[factory],[])
        born=[e for e in op.entities.values() if e.kind=='scout']
        self.assertEqual(len(born),1)
        self.assertEqual(born[0].order,('attack_move',(8,4)))


class PersistentBase019Tests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.path=Path(temporary.name)/'base.db';self.session=FrontierDemoSession(self.path,ruleset=5)
        self.sequence=0
        for kind,pos,duration in (('generator',[0,1],2),('refinery',[0,3],3),('factory',[3,0],4)):
            self.submit({'action':'build','kind':kind,'pos':pos})
            for _ in range(duration):self.session.step()
        self.factory=next(e['id'] for e in self.session.state()['entities']
                          if e['side']=='human' and e['kind']=='factory')

    def submit(self,payload):
        self.sequence+=1
        return self.session.action({**payload,'revision':self.session.state()['revision'],
                                    'request_id':'base019-'+str(self.sequence)})

    def checkpoint(self):
        with self.session.e.transaction() as db:
            return db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(self.session.battle,)).fetchone()[0]

    def test_rally_retry_after_clear_step_and_restart_keeps_current_state(self):
        request={'action':'command','unit':self.factory,'kind':'rally','target':[7,4],
                 'revision':self.session.state()['revision'],'request_id':'rally-original'}
        self.session.action(request);self.session.step()
        self.submit({'action':'command','unit':self.factory,'kind':'rally','target':None})
        before=self.session.state();saved=self.checkpoint()
        self.session=FrontierDemoSession(self.path,resume=True)
        self.assertEqual(self.session.state(),before);self.assertEqual(self.checkpoint(),saved)
        self.assertEqual(self.session.action(request),before)
        self.assertNotIn(self.factory,decode(self.checkpoint()).rally_points)
        with self.assertRaisesRegex(ValueError,'conflict'):
            self.session.action({**request,'target':[7,5]})
        self.assertEqual(self.checkpoint(),saved)

    def test_rally_uses_the_shared_command_budget_and_retry_is_free(self):
        first=None
        for index in range(16):
            request={'action':'command','unit':self.factory,'kind':'rally',
                     'target':[7,4] if index%2==0 else None,
                     'revision':self.session.state()['revision'],'request_id':'budget-'+str(index)}
            self.session.action(request)
            if first is None:first=request
        before=self.session.state();self.assertEqual(self.session.action(first),before)
        with self.assertRaisesRegex(ValueError,'budget'):
            self.submit({'action':'command','unit':self.factory,'kind':'rally','target':[7,4]})
        self.assertEqual(self.session.state(),before)
        with self.session.e.transaction() as db:
            self.assertEqual(self.session.f._command_cost(db,self.session.battle,before['tick']),16)

    def test_invalid_placement_or_rally_cannot_change_paid_state(self):
        before=self.session.state();saved=self.checkpoint()
        payloads=[{'action':'build','kind':'generator','pos':[4,1]},
                  {'action':'command','unit':'human-1','kind':'rally','target':[7,4]},
                  {'action':'command','unit':'android-2','kind':'rally','target':[7,4]}]
        payloads += [{'action':'command','unit':self.factory,'kind':'rally','target':target}
                     for target in ([True,4],[24,4],[4,1],{'x':7,'y':4},'human-1')]
        for payload in payloads:
            with self.subTest(payload=payload),self.assertRaises(ValueError):self.submit(payload)
            self.assertEqual(self.session.state(),before);self.assertEqual(self.checkpoint(),saved)

    def test_receipt_storage_failure_rolls_back_rally_and_revision(self):
        before=self.session.state();saved=self.checkpoint()
        with self.session.e.transaction() as db:
            db.execute("CREATE TRIGGER reject_rally019 BEFORE INSERT ON frontier_commands WHEN NEW.request='fail-rally' BEGIN SELECT RAISE(ABORT,'receipt unavailable'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.session.action({'action':'command','unit':self.factory,'kind':'rally','target':[7,4],
                                 'revision':before['revision'],'request_id':'fail-rally'})
        self.assertEqual(self.session.state(),before);self.assertEqual(self.checkpoint(),saved)

    def test_resume_cannot_reinterpret_v5_as_an_older_ruleset(self):
        before=self.path.read_bytes()
        with self.assertRaisesRegex(ValueError,'cannot change'):
            FrontierDemoSession(self.path,resume=True,ruleset=4)
        self.assertEqual(self.path.read_bytes(),before)


if __name__=='__main__':unittest.main()
