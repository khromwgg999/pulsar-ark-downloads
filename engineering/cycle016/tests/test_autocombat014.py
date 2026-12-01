"""Manual/auto share the v013 combat rules; test retries, scope and switching."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from pulsarark_lab.economy import Economy, MAX_AMOUNT
from pulsarark_lab.space_combat import SpaceCombat, TURN_LIMIT, MAX_AUTO_STEPS
from tools.space_combat_demo import CombatDemoSession
from tools.operation_demo import PreviewServer


class AutomaticCombatTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'demo.db'
        self.s=CombatDemoSession(self.path);self.c=self.s.combat
        self.g,self.p,self.eid=self.s.galaxy,self.s.player,self.s.encounter
        self.args=(self.g,self.p,self.eid)
        self.before=self.s.e.balance(self.p,'credits')
    def auto(self,rev=0,steps=1,policy='balanced',request='auto'):
        return self.c.auto(*self.args,request,rev,steps,policy)
    def act(self,rev=0,stance='attack',request='manual'):
        return self.c.act(*self.args,request,rev,stance)
    def view(self):return self.c.view(*self.args)
    def fixture_condition(self,hp=None,temp=None):
        with self.s.e.transaction() as db:
            if hp is not None:db.execute('UPDATE fleet_condition SET hp=? WHERE fleet=?',(hp,self.s.fleet))
            if temp is not None:db.execute('UPDATE fleet_condition SET temperature=? WHERE fleet=?',(temp,self.s.fleet))
    def test_auto_stops_at_terminal(self):
        out=self.auto(steps=8)
        self.assertEqual(len(out['steps']),3);self.assertEqual(out['battle']['state'],'won')
        self.assertEqual(out['battle']['hull_hp'],82);self.assertEqual(self.s.e.balance(self.p,'credits'),self.before+40)
        self.assertEqual(self.auto(steps=8),out)
        self.assertEqual(self.s.e.balance(self.p,'credits'),self.before+40)
        with self.assertRaisesRegex(ValueError,'stale'):self.auto(3,request='new')
    def test_manual_auto_same_commands_identical(self):
        other=self.path.with_name('clone.db')
        with sqlite3.connect(self.path) as source, sqlite3.connect(other) as dest:source.backup(dest)
        try:out=self.auto(steps=8)
        finally:source.close();dest.close()
        manual=SpaceCombat(Economy(other))
        for step in out['steps']:
            last=manual.act(*self.args,f'manual-{step["revision"]}',step['revision']-1,step['stance'])
        self.assertEqual(last,out['battle']);self.assertEqual(manual.e.balance(self.p,'credits'),self.s.e.balance(self.p,'credits'))
    def test_switch_and_restart(self):
        a=self.act();b=self.auto(1,request='switch')
        self.assertEqual((a['hull_hp'],b['battle']['hull_hp']),(91,82))
        self.c=SpaceCombat(Economy(self.path));self.assertEqual(self.auto(1,request='switch'),b)
        self.assertEqual(self.act(2,request='manual-again')['state'],'won')
        self.assertEqual(self.s.e.balance(self.p,'credits'),self.before+40)
    def test_overheat_cooling(self):
        self.fixture_condition(temp=80)
        out=self.auto()
        self.assertIn(out['steps'][0]['stance'],('vent','guard'))
        self.assertLess(out['battle']['temperature'],80);self.assertEqual(out['battle']['enemy_hp'],48)
        self.assertLess(self.act(1)['enemy_hp'],48)
    def test_cautious_retreat(self):
        self.fixture_condition(hp=45)
        out=self.auto(policy='cautious')
        self.assertEqual(out['steps'][0]['stance'],'withdraw');self.assertEqual(out['battle']['state'],'withdrawn')
        self.assertEqual(out['battle']['hull_hp'],45);self.assertEqual(self.s.e.balance(self.p,'credits'),self.before)
    def test_aggressive_accepts_risk(self):
        self.fixture_condition(hp=45)
        out=self.auto(policy='aggressive')
        self.assertEqual(out['steps'][0]['stance'],'attack');self.assertEqual(out['battle']['hull_hp'],36)
    def test_immediate_win_beats_caution(self):
        self.act();self.act(1,request='manual2');self.fixture_condition(hp=5)
        out=self.auto(2,policy='cautious')
        self.assertEqual(out['battle']['state'],'won');self.assertEqual(out['battle']['hull_hp'],5)
    def test_bad_arguments_no_mutation(self):
        initial=self.view()
        for rev,steps,policy in ((True,1,'balanced'),(-1,1,'balanced'),(0,False,'balanced'),(0,0,'balanced'),(0,MAX_AUTO_STEPS+1,'balanced'),(0,1,'invalid'),(0,1,[])):
            with self.subTest(rev=rev,steps=steps,policy=policy):
                with self.assertRaises(ValueError):self.auto(rev,steps,policy)
        self.assertEqual(self.view(),initial)
    def test_stale_and_conflicting_request(self):
        a=self.auto()
        with self.assertRaisesRegex(ValueError,'conflict'):self.auto(steps=2)
        with self.assertRaisesRegex(ValueError,'conflict'):self.act(request='auto')
        with self.assertRaisesRegex(ValueError,'stale'):self.auto(request='another')
        self.assertEqual(self.view(),a['battle'])
    def test_scope(self):
        with self.assertRaisesRegex(ValueError,'scope'):self.c.auto(self.g,'intruder',self.eid,'bad',0,8,'balanced')
        self.assertEqual(self.view()['revision'],0)
    def test_concurrent_manual_auto_same_revision(self):
        def call(fn):
            try:return fn()
            except ValueError as exc:return str(exc)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(call,[lambda:self.act(),lambda:self.auto()]))
        self.assertEqual(sum(isinstance(x,dict) for x in results),1);self.assertEqual(self.view()['revision'],1)
    def test_concurrent_same_auto_retry(self):
        with ThreadPoolExecutor(max_workers=6) as pool:out=list(pool.map(lambda _:self.auto(steps=8),range(12)))
        self.assertTrue(all(x==out[0] for x in out));self.assertEqual(self.s.e.balance(self.p,'credits'),self.before+40)
    def test_batch_rollback_midway(self):
        original=self.c._advance;count=0
        def fail(*args):
            nonlocal count
            count+=1
            out=original(*args)
            if count==2:raise RuntimeError('simulated failure')
            return out
        with patch.object(self.c,'_advance',side_effect=fail):
            with self.assertRaises(RuntimeError):self.auto(steps=8)
        self.assertEqual(self.view()['revision'],0);self.assertEqual(self.s.fit.view(self.g,self.p,self.s.fleet)['condition']['hp'],100)
        self.assertEqual(self.auto(steps=8)['battle']['state'],'won')
    def test_reward_at_balance_cap(self):
        with self.s.e.transaction() as db:db.execute("UPDATE balances SET amount=? WHERE owner=? AND resource='credits'",(MAX_AMOUNT-5,self.p))
        out=self.auto(steps=8);self.assertEqual(out['battle']['reward'],5)
        self.assertEqual(self.s.e.balance(self.p,'credits'),MAX_AMOUNT)
    def test_turn_limit_respected(self):
        # Trusted fixture positions active encounter one turn before deadline.
        with self.s.e.transaction() as db:db.execute('UPDATE space_encounters SET revision=? WHERE id=?',(TURN_LIMIT-1,self.eid))
        out=self.auto(TURN_LIMIT-1,8)
        self.assertEqual(len(out['steps']),1);self.assertEqual(out['battle']['revision'],TURN_LIMIT)
        self.assertEqual(out['battle']['state'],'withdrawn');self.assertEqual(out['battle']['reward'],0)
    def test_http_switch(self):
        with PreviewServer(0,'fixture-token',self.s) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                url=f'http://127.0.0.1:{server.server_port}'
                def send(data):
                    req=Request(url+'/action',data=json.dumps(data).encode(),headers={'X-Preview-Token':'fixture-token','Content-Type':'application/json'})
                    with urlopen(req,timeout=3) as r:return json.load(r)
                cmd={'action':'auto','request_id':'a','revision':0,'steps':1,'policy':'balanced'}
                a=send(cmd);self.assertEqual(send(cmd),a);self.assertEqual(a['battle']['revision'],1)
                with self.assertRaises(HTTPError) as err:send({**cmd,'request_id':'bad','steps':9})
                self.assertEqual(err.exception.code,400)
                b=send({'action':'stance','request_id':'m','revision':1,'stance':'attack'})
                self.assertEqual(b['battle']['revision'],2)
                c=send({**cmd,'request_id':'b','revision':2,'steps':8});self.assertEqual(c['battle']['state'],'won')
                self.assertEqual(len(c['receipt']['steps']),1)
            finally:server.shutdown();t.join(3)
