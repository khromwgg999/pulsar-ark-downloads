import concurrent.futures
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from pulsarark_lab.economy import Economy,MAX_AMOUNT
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.orbital_stations import TYPES
from pulsarark_lab.fleet import FleetTravel
from pulsarark_lab.fleet_fitting import FleetFitting
from pulsarark_lab.navigation import Lane
from pulsarark_lab.universe import generate_system
from pulsarark_lab.planetary_operations import Operation,REPAIR_COST,REPAIR_AMOUNT,REPAIR_COOLDOWN
from pulsarark_lab.battle_state import encode,decode
from tools.frontier_demo import FrontierDemoSession
from tools.operation_demo import PreviewServer

FIT=('core-I','drive-I','radiator-I','scanner','shield')
FIT2=('core-I','drive-I','radiator-I','scanner','cargo')

class StationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.e=Economy(Path(tmp.name)/'db');self.x=Exploration(self.e);self.x.register_world('g','station-seed',300)
        self.f=Frontier(self.e);self.f.bootstrap('g',4,range(100));self.f.register_human('g','p');self.f.register_human('g','q')
        for p in ('p','q'):
            self.e.seed_account(p,'credits',1000);self.e.seed_account(p,'ore',1500)
        with self.e.transaction() as db:
            self.body,i,j=db.execute("SELECT body,system_index,planet_index FROM frontier_sites WHERE galaxy='g' AND protected=1 AND owner IS NULL ORDER BY body LIMIT 1").fetchone()
        self.system=generate_system('station-seed',i).id
        self.x.record_scan('g','p',i,j);o=self.f.offer('g','p');self.f.choose('g','p',o['id'],'colonize')
    def level(self):
        self.f.upgrade_colony('g','p',self.body,'upgrade1');self.f.upgrade_colony('g','p',self.body,'upgrade2')
    def start(self,kind='observatory',request='station'):
        return self.f.build_station('g','p',self.body,kind,request)
    def advance(self,n):
        turn=self.f.overview('g','p')['turn']
        for i in range(turn,turn+n):self.f.advance_world('g',i)
    def test_requirements(self):
        with self.assertRaisesRegex(ValueError,'level'):self.start()
        self.level()
        with self.assertRaisesRegex(ValueError,'owned'):self.f.build_station('g','q',self.body,'observatory','steal')
        with self.assertRaisesRegex(ValueError,'unknown'):self.start('wrong')
        self.assertEqual(self.f.station_view('g','p'),[])
    def test_cost_and_completion(self):
        self.level();ore=self.e.balance('p','ore');credits=self.e.balance('p','credits')
        first=self.start();self.assertEqual(first['ready_turn'],6)
        self.assertEqual(self.e.balance('p','ore'),ore-TYPES['observatory'].ore)
        self.assertEqual(self.e.balance('p','credits'),credits-TYPES['observatory'].credits)
        self.advance(5);self.assertEqual(self.e.balance('p','data'),0)
        self.assertEqual(self.f.station_view('g','p')[0]['state'],'building')
        self.advance(1);self.assertEqual(self.e.balance('p','data'),3)
        self.assertEqual(self.f.station_view('g','p')[0]['state'],'active')
        self.f.advance_world('g',5);self.assertEqual(self.e.balance('p','data'),3)
        self.f=Frontier(self.e);self.advance(1);self.assertEqual(self.e.balance('p','data'),6)
        self.assertEqual(self.start(),first)
    def test_concurrent_retry(self):
        self.level();ore=self.e.balance('p','ore')
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:results=list(ex.map(lambda _:self.start(),range(16)))
        self.assertTrue(all(r==results[0] for r in results));self.assertEqual(self.e.balance('p','ore'),ore-140)
        with self.assertRaisesRegex(ValueError,'conflict'):self.start('logistics_hub')
        with self.assertRaisesRegex(ValueError,'occupied'):self.start('logistics_hub','second')
    def test_atomic_two_resources(self):
        self.level();self.e.transfer('drain','p','sink','credits',self.e.balance('p','credits'))
        ore=self.e.balance('p','ore')
        with self.assertRaisesRegex(ValueError,'credits'):self.start()
        self.assertEqual(self.e.balance('p','ore'),ore);self.assertFalse(self.f.station_view('g','p'))
    def test_output_cap_and_isolation(self):
        self.level();self.start('logistics_hub');self.e.seed_account('p','fuel',MAX_AMOUNT-1)
        self.advance(8);self.assertEqual(self.e.balance('p','fuel'),MAX_AMOUNT)
        self.advance(1);self.assertEqual(self.e.balance('p','fuel'),MAX_AMOUNT)
        self.assertFalse(self.f.station_view('g','q'))
        with self.assertRaises(ValueError):self.f.station_view('g','unregistered')
    def test_battle_lock_and_new_owner(self):
        # Trusted fixture simulates an active site lock and subsequent ownership
        # transfer; no new human-versus-human battle endpoint is introduced.
        self.level();self.start()
        with self.e.transaction() as db:
            db.execute("INSERT INTO frontier_battles VALUES('lock','g','q',?,'p',1,'active',0,0,'{}')",(self.body,))
        self.advance(7);self.assertEqual(self.e.balance('p','data'),0)
        self.assertEqual(self.f.station_view('g','p')[0]['state'],'building')
        with self.e.transaction() as db:
            db.execute("UPDATE frontier_battles SET state='won' WHERE id='lock'")
            db.execute("UPDATE frontier_sites SET owner='q',revision=revision+1 WHERE galaxy='g' AND body=?",(self.body,))
        self.advance(1);self.assertEqual(self.e.balance('q','data'),3);self.assertEqual(self.e.balance('p','data'),0)
        self.assertEqual(self.f.station_view('g','q')[0]['state'],'active');self.assertFalse(self.f.station_view('g','p'))
    def test_cannot_start_during_lock(self):
        self.level()
        with self.e.transaction() as db:db.execute("INSERT INTO frontier_battles VALUES('lock','g','q',?,'p',1,'active',0,0,'{}')",(self.body,))
        with self.assertRaisesRegex(ValueError,'locked'):self.start()
    def shipyard(self,activate=True):
        self.level();self.start('shipyard')
        self.travel=FleetTravel(self.e,{'g':(Lane(self.system,'elsewhere',1000),Lane('elsewhere',self.system,1000))},clock=lambda:1000)
        self.travel.register_fleet('fleet','p','g',self.system);self.travel.register_fleet('remote','p','g','elsewhere')
        self.travel.register_fleet('foreign','q','g',self.system);self.fit=FleetFitting(self.e)
        if activate:self.advance(10)
    def refit(self,fleet='fleet',request='fit',revision=0,slots=FIT):
        return self.fit.refit('g','p',fleet,self.body,request,revision,'ark-scout',slots)
    def test_shipyard_refit_persists(self):
        self.shipyard();before=self.e.balance('p','ore');r=self.refit()
        self.assertEqual(r['revision'],1);self.assertEqual(self.e.balance('p','ore'),before-r['cost'])
        self.assertEqual(self.refit(),r);self.assertEqual(self.e.balance('p','ore'),before-r['cost'])
        self.fit=FleetFitting(self.e);v=self.fit.view('g','p','fleet');self.assertEqual(v['slots'],list(FIT));self.assertEqual(v['offline_slots'],[4])
        self.assertEqual(self.refit(request='refit2',revision=1,slots=FIT2)['revision'],2)
        with self.assertRaisesRegex(ValueError,'stale'):self.refit(request='old',revision=1)
        with self.assertRaisesRegex(ValueError,'conflict'):self.refit(slots=FIT2)
    def test_shipyard_requires_completed_and_local(self):
        self.shipyard(False)
        with self.assertRaisesRegex(ValueError,'active'):self.refit()
        self.advance(10)
        with self.assertRaisesRegex(ValueError,'system'):self.refit(fleet='remote')
        with self.assertRaisesRegex(ValueError,'scope'):self.refit(fleet='foreign')
        self.e.seed_account('p','fuel',5)
        self.travel.launch('journey','fleet','p','g','elsewhere',allowed={self.system,'elsewhere'})
        with self.assertRaisesRegex(ValueError,'travelling'):self.refit()
        self.assertIsNone(self.fit.view('g','p','fleet'))
    def test_bad_fit_no_debit(self):
        self.shipyard();ore=self.e.balance('p','ore')
        with self.assertRaises(ValueError):self.refit(slots=('core-I','scanner',None,None,None))
        self.assertEqual(self.e.balance('p','ore'),ore)
        with self.assertRaises(ValueError):self.fit.view('g','q','fleet')
    def test_refit_revision_serialized(self):
        self.shipyard();before=self.e.balance('p','ore')
        def submit(i):
            try:return self.refit(request='fit'+str(i))
            except ValueError:return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:results=list(ex.map(submit,range(12)))
        applied=[x for x in results if x];self.assertEqual(len(applied),1);self.assertEqual(self.e.balance('p','ore'),before-applied[0]['cost'])

class RepairTests(unittest.TestCase):
    def setUp(self):
        self.op=Operation();self.m=self.op._add('human','harvester',(3,4));self.u=self.op._add('human','warden',(4,4));self.op.entities[self.u].hp=90;self.op.step()
    def repair(self):self.op.command('human',self.m,'repair',self.u)
    def test_repair_cost_and_cooldown(self):
        before=self.op.credits['human'];self.repair()
        self.assertEqual(self.op.entities[self.u].hp,90+REPAIR_AMOUNT);self.assertEqual(self.op.credits['human'],before-REPAIR_COST)
        with self.assertRaisesRegex(ValueError,'unavailable'):self.repair()
        for _ in range(REPAIR_COOLDOWN):self.op.step()
        self.repair();self.assertEqual(self.op.entities[self.u].hp,90+2*REPAIR_AMOUNT)
    def test_roundtrip_and_hp_cap(self):
        self.op.entities[self.u].hp=175;self.repair();self.assertEqual(self.op.entities[self.u].hp,180)
        other=decode(encode(self.op));self.assertEqual(other.entities[self.m].repair_ready,self.op.tick+REPAIR_COOLDOWN);self.assertEqual(encode(other),encode(self.op))
        with self.assertRaises(ValueError):other.command('human',self.m,'repair',self.u)
    def test_target_validation(self):
        for target in ('android-2',self.m,'missing',('x','y')):
            with self.assertRaises(ValueError):self.op.command('human',self.m,'repair',target)
        self.op.entities[self.u].pos=(10,10)
        with self.assertRaisesRegex(ValueError,'target'):self.repair()
        self.assertEqual(self.op.credits['human'],260)
    def test_repair_power_and_budget(self):
        self.op.credits['human']=0
        with self.assertRaisesRegex(ValueError,'resources'):self.repair()
        self.op.credits['human']=100;self.op._add('human','factory',(5,5));self.op._add('human','factory',(6,6))
        with self.assertRaisesRegex(ValueError,'power'):self.repair()
        self.assertEqual(self.op.entities[self.u].hp,90)
    def test_old_checkpoint_still_roundtrips(self):
        op=Operation();raw=encode(op);self.assertNotIn('repair_ready',raw);self.assertEqual(encode(decode(raw)),raw)
    def test_persistent_http_retry(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);path=Path(tmp.name)/'demo.db';s=FrontierDemoSession(path)
        with s.e.transaction() as db:
            op=decode(db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(s.battle,)).fetchone()[0]);m=op._add('human','harvester',(2,1));u=op._add('human','warden',(3,1));op.entities[u].hp=90;op.entities[m].ready=0
            db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',(encode(op),s.battle))
        server=PreviewServer(0,'fixture-token',s);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            def send(payload):
                req=Request('http://127.0.0.1:'+str(server.server_port)+'/action',data=json.dumps(payload).encode(),headers={'X-Preview-Token':'fixture-token','Content-Type':'application/json'})
                with urlopen(req,timeout=3) as r:return json.load(r)
            cmd={'action':'command','unit':m,'kind':'repair','target':u,'request_id':'repair-1','revision':0}
            out=send(cmd);self.assertEqual(out['credits'],260-REPAIR_COST);self.assertEqual(out['revision'],1);self.assertEqual(send(cmd),out)
            with self.assertRaises(HTTPError) as err:send({**cmd,'request_id':'repair-2','revision':1})
            self.assertEqual(err.exception.code,400)
        finally:server.shutdown();thread.join(3);server.server_close()
        restored=FrontierDemoSession(path,resume=True);self.assertEqual(restored.state()['credits'],260-REPAIR_COST)
        self.assertEqual(next(e for e in restored.state()['entities'] if e['id']==m)['repair_ready'],REPAIR_COOLDOWN)
