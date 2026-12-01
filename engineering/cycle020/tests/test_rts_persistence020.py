"""Traffic priority and deployment survive trusted checkpoints and SQL commands."""
import copy
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import planetary_layout, tactical_groups
from tools.frontier_demo import FrontierDemoSession


def waiting_fixture():
    """Preplaced units isolate a convoy; ordinary paid play is tested below."""
    op=Operation(ruleset=6)
    rear=op._add('human','scout',(5,8))
    front=op._add('human','scout',(6,8))
    for uid in (rear,front):op.entities[uid].ready=0
    op.command('human',front,'hold',None)
    op.command('human',rear,'move',(6,8))
    op.step();op.step()
    return op,rear,front


class TrafficCheckpoint020Tests(unittest.TestCase):
    def test_blocked_priority_roundtrip_then_friendly_chain_advances_together(self):
        op,rear,front=waiting_fixture()
        self.assertEqual(op.traffic_wait,{rear:2})
        saved=encode(op);other=decode(saved)
        self.assertEqual(encode(other),saved)
        other.traffic_wait[rear]=1
        self.assertEqual(op.traffic_wait[rear],2)
        other=decode(saved)
        for current in (op,other):current.command('human',front,'move',(7,8))
        op.step();other.step()
        self.assertEqual(encode(op),encode(other))
        self.assertEqual(op.entities[rear].pos,(6,8))
        self.assertEqual(op.entities[front].pos,(7,8))
        self.assertEqual(op.traffic_wait,{})
        for _ in range(4):
            op.step();other.step();self.assertEqual(encode(op),encode(other))

    def test_invalid_wait_members_and_missing_new_fields_are_rejected(self):
        op,rear,front=waiting_fixture();good=json.loads(encode(op))
        for waits in (None,[],{rear:0},{rear:-1},{rear:True},{rear:'2'},
                      {rear:3},{rear:256},{front:1},{'human-1':1},{'missing':1}):
            bad=copy.deepcopy(good);bad['traffic_wait']=waits
            with self.subTest(waits=waits),self.assertRaises(ValueError):decode(json.dumps(bad))
        for field in ('traffic_wait','deployment'):
            bad=copy.deepcopy(good);del bad[field]
            with self.subTest(field=field),self.assertRaises(ValueError):decode(json.dumps(bad))
        self.assertEqual(encode(op),json.dumps(good,sort_keys=True,separators=(',',':')))

    def test_deployment_and_remaining_ore_resume_exactly_after_sector_swap(self):
        op=Operation(ruleset=6)
        op.starts={side:op.starts[other] for side,other in (('human','android'),('android','human'))}
        for entity in op.entities.values():entity.pos=op.starts[entity.side]
        miner=op._add('human','harvester',(19,20))
        op.entities[miner].ready=0;op.command('human',miner,'harvest',(20,20))
        op.step()
        saved=encode(op);other=decode(saved)
        self.assertEqual(encode(other),saved)
        self.assertEqual(other.starts['human'],(21,21))
        self.assertEqual(other.deposits[(20,20)],175)
        self.assertEqual(other.entities[miner].cargo,5)
        self.assertEqual(planetary_layout.local_key(other,'human',(23,22)),(0,1))
        self.assertEqual(other.view('human')['capture_cells'],list(planetary_layout.capture_cells(24)))

    def test_malformed_deployment_cannot_change_orientation_silently(self):
        op,_,_=waiting_fixture();good=json.loads(encode(op))
        for deployment in (None,[],{}, {'human':[1,1]},
                           {'human':[1,1],'android':[1,1]},
                           {'human':[True,1],'android':[21,21]},
                           {'human':[2,2],'android':[21,21]},
                           {'human':[1,1],'android':[21,21],'other':[1,1]}):
            bad=copy.deepcopy(good);bad['deployment']=deployment
            with self.subTest(deployment=deployment),self.assertRaises(ValueError):decode(json.dumps(bad))
        bad=copy.deepcopy(good)
        bad['deployment']={'human':[21,21],'android':[1,1]}
        with self.assertRaisesRegex(ValueError,'headquarters'):decode(json.dumps(bad))
        # A completed battle may legitimately lack the destroyed HQ.
        gone=copy.deepcopy(good)
        gone['entities']=[e for e in gone['entities'] if e['id']!='android-2']
        gone['winner']='human'
        self.assertEqual(decode(json.dumps(gone)).winner,'human')

    def test_all_four_core_cells_block_construction_and_saved_footprints(self):
        op=Operation(ruleset=6)
        building=op._add('human','generator',(10,10));op.entities[building].ready=0
        saved=encode(op)
        for cell in planetary_layout.objective_cells(op):
            with self.subTest(cell=cell),self.assertRaises(ValueError):op.build('human','generator',cell)
            self.assertEqual(encode(op),saved)
            bad=json.loads(saved)
            next(e for e in bad['entities'] if e['id']==building)['pos']=list(cell)
            with self.assertRaises(ValueError):decode(json.dumps(bad))

    def test_legacy_formats_reject_traffic_and_keep_old_public_geometry(self):
        for version in range(1,6):
            op=Operation(ruleset=version);good=json.loads(encode(op))
            self.assertNotIn('objective_cells',op.view('human'))
            self.assertNotIn('capture_cells',op.view('human'))
            for field in ('deployment','traffic_wait'):
                self.assertNotIn(field,good)
                bad=copy.deepcopy(good);bad[field]={}
                with self.subTest(version=version,field=field),self.assertRaises(ValueError):decode(json.dumps(bad))
            self.assertEqual(encode(decode(encode(op))),encode(op))

    def test_new_outer_capture_cells_settle_and_opposite_edge_contests(self):
        for contested in (False,True):
            op=Operation(ruleset=6)
            unit=op._add('human','scout',(10,11));op.entities[unit].ready=0
            op.command('human',unit,'stop',None)
            if contested:
                enemy=op._add('android','scout',(13,12));op.entities[enemy].ready=0
                op.command('android',enemy,'stop',None)
            self.assertGreater(op._distance((10,11),op.objective),1)
            for _ in range(7):op.step()
            restored=decode(encode(op))
            for _ in range(8):
                op.step();restored.step();self.assertEqual(encode(op),encode(restored))
            if contested:
                self.assertIsNone(op.winner);self.assertEqual(op.capture,{'human':0,'android':0})
            else:
                self.assertEqual(op.winner,'human');self.assertEqual(op.capture['human'],15)
                saved=encode(op);op.step();self.assertEqual(encode(op),saved)

    def test_invalid_command_preserves_wait_and_successful_group_stop_clears_it(self):
        op,rear,front=waiting_fixture();saved=encode(op)
        for uid,kind,target in ((rear,'move',(True,4)),(rear,'attack','missing'),
                                ('android-2','move',(8,8))):
            with self.subTest(kind=kind),self.assertRaises(ValueError):op.command('human',uid,kind,target)
            self.assertEqual(encode(op),saved)
        with self.assertRaises(ValueError):tactical_groups.apply(op,'human',[rear,'android-2'],'stop',None)
        self.assertEqual(encode(op),saved)
        tactical_groups.apply(op,'human',[rear,front],'stop',None)
        self.assertEqual(op.traffic_wait,{})
        self.assertEqual(encode(decode(encode(op))),encode(op))


class PersistentTraffic020Tests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.directory=Path(temporary.name);self.path=self.directory/'traffic.db'
        self.session=FrontierDemoSession(self.path,ruleset=6);self.sequence=0
        for kind,pos,duration in (('generator',[0,1],2),('refinery',[0,3],3),('factory',[3,0],4)):
            self.submit({'action':'build','kind':kind,'pos':pos})
            for _ in range(duration):self.session.step()
        factory=next(e['id'] for e in self.session.state()['entities'] if e['side']=='human' and e['kind']=='factory')
        for _ in range(2):
            self.submit({'action':'train','factory':factory,'kind':'scout'})
            self.session.step();self.session.step()
        self.units=[e['id'] for e in self.session.state()['entities'] if e['side']=='human' and e['kind']=='scout']
        self.assertEqual(len(self.units),2);self.assertEqual(self.session.state()['credits'],15)
        self.original={'action':'command','unit':self.units[0],'kind':'move','target':[1,1],
                       'revision':self.session.state()['revision'],'request_id':'original-blocked-move'}
        self.session.action(self.original);self.session.step();self.session.step()
        self.assertEqual(decode(self.checkpoint()).traffic_wait[self.units[0]],2)

    def submit(self,payload):
        self.sequence+=1
        return self.session.action({**payload,'revision':self.session.state()['revision'],
                                    'request_id':'traffic020-'+str(self.sequence)})

    def checkpoint(self,session=None):
        session=session or self.session
        with session.e.transaction() as db:
            return db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(session.battle,)).fetchone()[0]

    def test_real_database_reopen_and_independent_continuation_keep_priority(self):
        control_path=self.directory/'independent.db'
        with closing(sqlite3.connect(self.path)) as source,closing(sqlite3.connect(control_path)) as target:
            source.backup(target)
        before=self.session.state();saved=self.checkpoint()
        self.session=FrontierDemoSession(self.path,resume=True)
        control=FrontierDemoSession(control_path,resume=True)
        self.assertEqual(self.session.state(),before);self.assertEqual(self.checkpoint(),saved)
        for session in (self.session,control):
            session.action({'action':'group','units':self.units,'kind':'move','target':[8,5],
                            'revision':session.state()['revision'],'request_id':'release-convoy'})
        for _ in range(8):
            self.session.step();control.step()
            self.assertEqual(self.session.state(),control.state())
            self.assertEqual(self.checkpoint(),self.checkpoint(control))

    def test_old_retry_does_not_restore_wait_after_new_order_and_restart(self):
        self.submit({'action':'command','unit':self.units[0],'kind':'stop','target':None})
        self.session.step();before=self.session.state();saved=self.checkpoint()
        self.session=FrontierDemoSession(self.path,resume=True)
        self.assertEqual(self.session.action(self.original),before)
        self.assertEqual(self.checkpoint(),saved)
        self.assertNotIn(self.units[0],decode(saved).traffic_wait)
        with self.assertRaisesRegex(ValueError,'conflict'):
            self.session.action({**self.original,'target':[7,5]})
        self.assertEqual(self.checkpoint(),saved)

    def test_failed_receipt_restores_order_wait_revision_and_checkpoint(self):
        before=self.session.state();saved=self.checkpoint()
        with self.session.e.transaction() as db:
            db.execute("CREATE TRIGGER reject_stop020 BEFORE INSERT ON frontier_commands WHEN NEW.request='fail-stop' BEGIN SELECT RAISE(ABORT,'receipt unavailable'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.session.action({'action':'command','unit':self.units[0],'kind':'stop','target':None,
                                 'revision':before['revision'],'request_id':'fail-stop'})
        self.assertEqual(self.session.state(),before);self.assertEqual(self.checkpoint(),saved)

    def test_group_orders_and_wait_resets_share_sixteen_command_budget(self):
        first=None
        for index in range(8):
            request={'action':'group','units':self.units,'kind':'stop','target':None,
                     'revision':self.session.state()['revision'],'request_id':'group-budget-'+str(index)}
            self.session.action(request)
            if first is None:first=request
        before=self.session.state();saved=self.checkpoint()
        self.assertEqual(self.session.action(first),before)
        with self.assertRaisesRegex(ValueError,'budget'):
            self.submit({'action':'command','unit':self.units[0],'kind':'move','target':[8,5]})
        self.assertEqual(self.session.state(),before);self.assertEqual(self.checkpoint(),saved)
        with self.session.e.transaction() as db:
            self.assertEqual(self.session.f._command_cost(db,self.session.battle,before['tick']),16)

    def test_resume_cannot_reinterpret_v6_as_v5(self):
        before=self.path.read_bytes()
        with self.assertRaisesRegex(ValueError,'cannot change'):
            FrontierDemoSession(self.path,resume=True,ruleset=5)
        self.assertEqual(self.path.read_bytes(),before)


if __name__=='__main__':unittest.main()
