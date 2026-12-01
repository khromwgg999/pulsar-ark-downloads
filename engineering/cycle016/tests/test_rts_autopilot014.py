"""Bounded RTS automation and persistent mode changes."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from pulsarark_lab.battle_state import encode, decode
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import planetary_autopilot as ai
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER
from tools.operation_demo import DemoSession, PreviewServer


class ControllerTests(unittest.TestCase):
    def test_manual_no_orders(self):
        op=Operation();before=encode(op)
        self.assertEqual(ai.apply(op,'manual'),0);self.assertEqual(encode(op),before)
    def test_budget_zero_and_bound(self):
        op=Operation();before=encode(op)
        self.assertEqual(ai.apply(op,'auto',0),0);self.assertEqual(encode(op),before)
        self.assertEqual(ai.apply(op,'auto',1),1);self.assertEqual(op.credits['human'],220)
        for bad in (False,-1,17,1.5):
            with self.assertRaises(ValueError):ai.apply(op,'auto',bad)
    def test_assist_no_spending_preserve_orders(self):
        op=Operation();scout=op._add('human','scout',(5,5));rover=op._add('human','rover',(5,6));h=op._add('human','harvester',(3,4))
        op.command('human',scout,'move',(6,5));before=op.credits['human']
        self.assertEqual(ai.apply(op,'assist'),2)
        self.assertEqual(op.credits['human'],before);self.assertEqual(op.entities[scout].order,('move',(6,5)))
        self.assertEqual(op.entities[rover].order[0],'move');self.assertEqual(op.entities[h].order[0],'harvest')
        self.assertEqual(ai.apply(op,'assist'),0)
    def test_assist_no_hidden_target(self):
        op=Operation();u=op._add('human','scout',(3,5));v=op._add('android','scout',(20,20))
        self.assertNotIn(v,op.visible('human'));ai.apply(op,'assist')
        self.assertEqual(op.entities[u].order[0],'move');self.assertNotEqual(op.entities[u].order[1],v)
    def test_automatic_build_train_and_repair(self):
        op=Operation();h=op._add('human','harvester',(3,4));u=op._add('human','scout',(4,4));op.entities[u].hp=20;op.tick=2
        ai.apply(op,'auto')
        self.assertEqual(op.entities[u].hp,44);self.assertEqual(op.entities[h].repair_ready,8)
        self.assertEqual(op.credits['human'],208)  # 40 for generator, 12 for repair
        for _ in range(10):
            ai.apply(op,'auto');op.step()
        self.assertTrue(any(x.kind=='factory' and x.side=='human' for x in op.entities.values()))
        self.assertGreaterEqual(op.credits['human'],0)
    def test_distinct_objective_slots(self):
        op=Operation();units=[op._add('human','scout',(3,i+4)) for i in range(4)]
        ai.apply(op,'assist')
        targets=[op.entities[u].order[1] for u in units];self.assertEqual(len(set(targets)),4)
    def test_deterministic_checkpoint(self):
        op=Operation();other=decode(encode(op))
        for _ in range(60):
            if op.winner:break
            for b in (op,other):ai.apply(b,'auto');b.android_turn();b.step()
            self.assertEqual(encode(op),encode(other))
    def test_full_auto_can_win_without_direct_commands(self):
        op=Operation()
        # Idle opponent is a deterministic demonstration, not a balance result.
        for _ in range(150):
            if op.winner:break
            ai.apply(op,'auto');op.step()
        self.assertEqual(op.winner,'human')
    def test_demo_adapter_modes(self):
        s=DemoSession();self.assertEqual(s.state()['control_mode'],'manual')
        s.action({'action':'control','mode':'auto'});s.step();self.assertEqual(s.state()['credits'],220)
        with self.assertRaisesRegex(ValueError,'take manual'):s.action({'action':'build','kind':'generator','pos':[1,2]})
        s.action({'action':'control','mode':'manual'});self.assertEqual(s.state()['control_mode'],'manual')


class PersistentControlTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.path=Path(tmp.name)/'preview.db'
        self.s=FrontierDemoSession(self.path);self.f=self.s.f;self.b=self.s.battle
    def set_mode(self,mode,rev=0,request='mode'):
        return self.f.set_battle_control(GALAXY,PLAYER,self.b,request,rev,mode)
    def test_switch_persistence_and_no_reset(self):
        before=self.s.state();self.assertEqual(before['control_mode'],'manual')
        self.assertEqual(self.set_mode('auto'),1);after=self.s.state()
        self.assertEqual(after['credits'],before['credits']);self.assertEqual(after['entities'],before['entities']);self.assertEqual(after['tick'],0)
        self.s.step();advanced=self.s.state();self.assertEqual(advanced['credits'],220)
        restored=FrontierDemoSession(self.path,resume=True);self.assertEqual(restored.state(),advanced)
        self.set_mode('manual',advanced['revision'],'manual');final=self.s.state()
        self.assertEqual(final['credits'],advanced['credits']);self.assertEqual(final['entities'],advanced['entities']);self.assertEqual(final['tick'],advanced['tick'])
        self.assertEqual(final['control_mode'],'manual')
    def test_revision_and_idempotent_mode(self):
        self.assertEqual(self.set_mode('auto'),1);self.assertEqual(self.set_mode('auto'),1)
        with self.assertRaisesRegex(ValueError,'conflict'):self.set_mode('manual')
        with self.assertRaisesRegex(ValueError,'stale'):self.set_mode('manual',request='new')
        with self.assertRaisesRegex(ValueError,'conflict'):self.f.command(GALAXY,PLAYER,self.b,'mode',0,'build','factory',(2,1))
    def test_manual_orders_blocked_in_auto(self):
        self.set_mode('auto')
        with self.assertRaisesRegex(ValueError,'take manual'):self.f.command(GALAXY,PLAYER,self.b,'build',1,'build','factory',(2,1))
        self.set_mode('assist',1,'assist')
        self.f.command(GALAXY,PLAYER,self.b,'build',2,'build','factory',(2,1));self.assertEqual(self.s.state()['credits'],175)
    def test_mode_scope(self):
        with self.assertRaisesRegex(ValueError,'unknown battle'):self.f.set_battle_control(GALAXY,'intruder',self.b,'bad',0,'auto')
        self.assertEqual(self.s.state()['control_mode'],'manual')
    def test_concurrent_switch_and_manual(self):
        def call(fn):
            try:return fn()
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=2) as pool:r=list(pool.map(call,[lambda:self.set_mode('auto'),lambda:self.f.command(GALAXY,PLAYER,self.b,'build',0,'build','factory',(2,1))]))
        self.assertEqual(sum(v is not None for v in r),1);self.assertEqual(self.s.state()['revision'],1)
    def test_duplicate_tick_does_not_spend_twice(self):
        self.set_mode('auto');self.f.advance_battle(self.b,0);a=self.s.state();self.f.advance_battle(self.b,0);self.assertEqual(self.s.state(),a)
    def test_shared_budget(self):
        # Mode changes occupy the same command budget as manual orders.
        for i in range(16):self.set_mode('auto' if i%2 else 'assist',i,str(i))
        self.s.step();self.assertEqual(self.s.state()['credits'],260)
        self.s.step();self.assertEqual(self.s.state()['credits'],220)
    def test_autonomous_persistent_conquest(self):
        before=self.s.state();self.assertNotEqual(before['frontier']['owner'],PLAYER)
        self.set_mode('auto')
        for _ in range(400):
            if self.s.state()['state']!='active':break
            self.s.step()
        final=self.s.state();self.assertEqual(final['state'],'won')
        self.assertEqual(final['frontier']['owner'],PLAYER)
        self.assertEqual(final['tick'],81)
        self.f.advance_battle(self.b,final['tick']-1)
        self.assertEqual(self.s.state(),final)
        self.assertEqual(FrontierDemoSession(self.path,resume=True).state(),final)
        with self.assertRaisesRegex(ValueError,'stale'):self.set_mode('manual',final['revision'],'late')

    def test_http_switch(self):
        with PreviewServer(0,'fixture-token',self.s) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                url=f'http://127.0.0.1:{server.server_port}'
                def send(data):
                    req=Request(url+'/action',data=json.dumps(data).encode(),headers={'X-Preview-Token':'fixture-token','Content-Type':'application/json'})
                    with urlopen(req,timeout=3) as r:return json.load(r)
                cmd={'action':'control','request_id':'a','revision':0,'mode':'auto'}
                self.assertEqual(send(cmd)['control_mode'],'auto');self.s.step()
                rev=self.s.state()['revision']
                with self.assertRaises(HTTPError) as err:send({'action':'build','request_id':'b','revision':rev,'kind':'factory','pos':[2,1]})
                self.assertEqual(err.exception.code,400)
                out=send({'action':'control','request_id':'c','revision':rev,'mode':'manual'});self.assertEqual(out['control_mode'],'manual')
            finally:server.shutdown();t.join(3)
