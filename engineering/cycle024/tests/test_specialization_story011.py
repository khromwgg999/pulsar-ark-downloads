import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.economy import Economy, MAX_AMOUNT
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.colony_specialization import SPECIALIZATION_COST, android_discount, AI_DISCOUNT
from pulsarark_lab.research import Research, Technology
from pulsarark_lab.fleet import FleetTravel
from pulsarark_lab.navigation import Lane
from pulsarark_lab.story import REWARD
from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.tactical_groups import apply
from pulsarark_lab.planetary_operations import Operation
from tools.frontier_demo import FrontierDemoSession, GALAXY, PLAYER


class StoryTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.e=Economy(Path(t.name)/'db');self.x=Exploration(self.e);self.x.register_world('g','demo-seed',300)
        self.f=Frontier(self.e);self.f.bootstrap('g',4,range(100));self.f.register_human('g','p')
        self.e.seed_account('p','credits',1000);self.e.seed_account('p','ore',1000)
        with self.e.transaction() as db:
            self.site=db.execute("SELECT body,system_index,planet_index,resource FROM frontier_sites WHERE galaxy='g' AND protected=1 AND owner IS NULL ORDER BY body LIMIT 1").fetchone()
            self.enemy=db.execute("SELECT body,system_index,planet_index,owner FROM frontier_sites WHERE galaxy='g' AND owner IS NOT NULL ORDER BY body LIMIT 1").fetchone()
        self.x.record_scan('g','p',self.site[1],self.site[2]);o=self.f.offer('g','p');self.f.choose('g','p',o['id'],'colonize')
        self.body=self.site[0]

    def level(self,n=2):
        for i in range(n):self.f.upgrade_colony('g','p',self.body,'upgrade-'+str(i))

    def campaign(self,route='diplomacy'):
        self.f.begin_campaign('g','p',self.body);self.level();self.f.specialize_colony('g','p',self.body,'science','role')
        self.f.advance_campaign('g','p','1','continue');self.f.advance_campaign('g','p','2','continue')
        self.assertEqual(self.f.advance_campaign('g','p','3',route),{'stage':'route','route':route})

    def contact(self):
        self.x.record_scan('g','p',self.enemy[1],self.enemy[2]);return self.enemy[3]

    def test_requirements_and_ownership(self):
        with self.assertRaisesRegex(ValueError,'level'):self.f.specialize_colony('g','p',self.body,'science','role')
        with self.assertRaises(ValueError):self.f.specialize_colony('g','p',self.enemy[0],'industry','role')
        self.level(1)
        with self.assertRaises(ValueError):self.f.specialize_colony('g','p',self.body,'unknown','role')
        self.e.transfer('drain-ore','p','sink','ore',self.e.balance('p','ore'))
        with self.assertRaisesRegex(ValueError,'insufficient'):self.f.specialize_colony('g','p',self.body,'science','role')
        self.assertIsNone(self.f.overview('g','p')['known_sites'][0]['specialization'])

    def test_role_cost_retry_and_output(self):
        self.level();old=self.e.balance('p','ore')
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            self.assertEqual(list(ex.map(lambda _:self.f.specialize_colony('g','p',self.body,'science','r'),range(12))),['science']*12)
        self.assertEqual(self.e.balance('p','ore'),old-SPECIALIZATION_COST)
        with self.assertRaisesRegex(ValueError,'conflict'):self.f.specialize_colony('g','p',self.body,'industry','r')
        with self.assertRaisesRegex(ValueError,'already specialized'):self.f.specialize_colony('g','p',self.body,'science','new')
        self.f.advance_world('g',0);self.assertEqual(self.e.balance('p','data'),2)
        self.f.advance_world('g',0);self.assertEqual(self.e.balance('p','data'),2)
        self.f=Frontier(self.e);self.assertEqual(self.f.overview('g','p')['known_sites'][0]['specialization'],'science')
        self.f.advance_world('g',1);self.assertEqual(self.e.balance('p','data'),4)

    def test_logistics_and_cap(self):
        self.level(1);self.f.specialize_colony('g','p',self.body,'logistics','r')
        self.e.seed_account('p','fuel',MAX_AMOUNT-1);self.f.advance_world('g',0);self.f.advance_world('g',1)
        self.assertEqual(self.e.balance('p','fuel'),MAX_AMOUNT)

    def test_industry_income(self):
        self.level(1);self.f.specialize_colony('g','p',self.body,'industry','r');before=self.e.balance('p','ore');self.f.advance_world('g',0)
        self.assertEqual(self.e.balance('p','ore')-before,1+self.site[3]//25+1+2)

    def test_specialization_survives_conquest(self):
        self.contact();self.f.advance_world('g',0);self.f.advance_world('g',1)
        o=self.f.offer('g','p');bid=self.f.choose('g','p',o['id'],'operation')['battle']
        with self.e.transaction() as db:
            db.execute("INSERT OR IGNORE INTO frontier_infrastructure VALUES('g',?,2)",(self.enemy[0],))
            db.execute("INSERT INTO frontier_specializations VALUES('g',?,'logistics') ON CONFLICT(galaxy,body) DO UPDATE SET role='logistics'",(self.enemy[0],))
            op=decode(db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(bid,)).fetchone()[0]);op._add('human','scout',op.objective);op.capture['human']=14
            db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',(encode(op),bid))
        self.assertEqual(self.f.advance_battle(bid,0),'won');s=next(s for s in self.f.overview('g','p')['known_sites'] if s['body']==self.enemy[0]);self.assertEqual((s['owner'],s['specialization']),('p','logistics'))
        self.f.advance_world('g',2);self.assertEqual(self.e.balance('p','fuel'),2)

    def test_ai_auto_profiles_and_no_more_colonies(self):
        for t in range(300):self.f.advance_world('g',t)
        with self.e.transaction() as db:
            rows=db.execute("SELECT a.style,p.role FROM frontier_specializations p JOIN frontier_sites s ON s.galaxy=p.galaxy AND s.body=p.body JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE a.kind='android'").fetchall()
            self.assertTrue(rows);self.assertTrue(all(role=={'scientist':'science','merchant':'industry','expansionist':'logistics','guardian':'logistics'}[style] for style,role in rows));self.assertLessEqual(db.execute("SELECT count(*) FROM frontier_sites s JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE a.kind='android'").fetchone()[0],8)

    def test_specialized_data_consumed_by_research(self):
        self.level();self.f.specialize_colony('g','p',self.body,'science','role');self.f.advance_world('g',0)
        now=[1000];r=Research(self.e,[Technology('spectral-lab',100,(('data',2),))],clock=lambda:now[0])
        self.assertEqual(r.start('research','p','g','spectral-lab'),(1100,'pending'));self.assertEqual(self.e.balance('p','data'),0)
        now[0]=1100;self.assertEqual(r.complete('research','p','g'),'completed')

    def test_specialized_fuel_consumed_by_fleet(self):
        self.level();self.f.specialize_colony('g','p',self.body,'logistics','role');self.f.advance_world('g',0)
        now=[1000];travel=FleetTravel(self.e,{'g':(Lane('home','frontier',2000),)},clock=lambda:now[0]);travel.register_fleet('fleet','p','g','home')
        j=travel.launch('journey','fleet','p','g','frontier',allowed={'home','frontier'});self.assertEqual(j.fuel,2);self.assertEqual(self.e.balance('p','fuel'),0)
        now[0]=3000;self.assertEqual(travel.arrive('journey','p','g').state,'arrived')

    def test_legacy_developed_android_colony_gets_role_without_reset(self):
        body,_,_,aid=self.enemy
        with self.e.transaction() as db:
            db.execute("INSERT INTO frontier_infrastructure VALUES('g',?,3)",(body,))
            previous=db.execute("SELECT owner,revision FROM frontier_sites WHERE galaxy='g' AND body=?",(body,)).fetchone()
        self.f=Frontier(self.e);self.f.advance_world('g',0)
        with self.e.transaction() as db:
            self.assertEqual(db.execute("SELECT owner,revision FROM frontier_sites WHERE galaxy='g' AND body=?",(body,)).fetchone(),previous)
            self.assertEqual(db.execute("SELECT level FROM frontier_infrastructure WHERE galaxy='g' AND body=?",(body,)).fetchone(),(3,))
            self.assertIsNotNone(db.execute("SELECT role FROM frontier_specializations WHERE galaxy='g' AND body=?",(body,)).fetchone())

    def test_android_specialization_cost_incentive_is_bounded(self):
        with self.e.transaction() as db:
            body,_,_,aid=self.enemy
            db.execute("INSERT INTO frontier_specializations VALUES('g',?,'science')",(body,))
            self.assertEqual(android_discount(db,'g',aid,'research'),AI_DISCOUNT)
            self.assertEqual(android_discount(db,'g',aid,'expand'),0)
            self.assertEqual(android_discount(db,'g',aid,'fleet'),0)
            db.execute("UPDATE frontier_sites SET owner='p' WHERE galaxy='g' AND body=?",(body,))
            self.assertEqual(android_discount(db,'g',aid,'research'),0)

    def test_story_cannot_skip_or_switch(self):
        self.assertIsNone(self.f.campaign_view('g','p'))
        with self.assertRaises(ValueError):self.f.begin_campaign('g','p',self.enemy[0])
        a=self.f.begin_campaign('g','p',self.body);self.assertEqual(a,self.f.begin_campaign('g','p',self.body))
        for c in ('continue','claim','operations'):
            with self.assertRaises(ValueError):self.f.advance_campaign('g','p','early',c)
        self.level();self.f.advance_campaign('g','p','a','continue')
        with self.assertRaises(ValueError):self.f.advance_campaign('g','p','b','continue')
        self.f.specialize_colony('g','p',self.body,'science','r');self.f.advance_campaign('g','p','b','continue');self.f.advance_campaign('g','p','c','diplomacy')
        with self.assertRaises(ValueError):self.f.advance_campaign('g','p','new','operations')
        with self.assertRaises(ValueError):self.f.advance_campaign('g','p','new','continue')
        self.assertEqual(self.f.campaign_view('g','p')['stage'],'route')

    def test_peaceful_story_actual_contract_and_exactly_once_reward(self):
        self.campaign();aid=self.contact();cid=self.f.offer_contract('g','p',aid)['id']
        before=self.e.balance('p','credits');self.f.complete_contract('g','p',cid);self.f.complete_contract('g','p',cid)
        self.assertEqual([x['kind'] for x in self.f.overview('g','p')['history']].count('contract_completed'),1)
        self.assertEqual(self.f.advance_campaign('g','p','4','continue')['stage'],'complete')
        self.f=Frontier(self.e)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:results=list(ex.map(lambda _:self.f.advance_campaign('g','p','5','claim'),range(12)))
        self.assertTrue(all(r['stage']=='claimed' for r in results));self.assertEqual(self.e.balance('p','credits'),before+REWARD)
        with self.assertRaises(ValueError):self.f.advance_campaign('g','p','again','claim')
        with self.assertRaisesRegex(ValueError,'conflict'):self.f.advance_campaign('g','p','5','continue')

    def test_old_contract_not_counted(self):
        aid=self.contact();cid=self.f.offer_contract('g','p',aid)['id'];self.f.complete_contract('g','p',cid)
        self.campaign();self.f.complete_contract('g','p',cid)
        with self.assertRaisesRegex(ValueError,'incomplete'):self.f.advance_campaign('g','p','4','continue')

    def test_story_player_and_galaxy_scope(self):
        self.campaign();self.f.register_human('g','q');self.assertIsNone(self.f.campaign_view('g','q'))
        with self.assertRaises(ValueError):self.f.advance_campaign('g','q','4','claim')
        with self.assertRaises(ValueError):self.f.campaign_view('other','p')

    def test_operations_route(self):
        self.campaign('operations');self.contact();self.f.advance_world('g',0);self.f.advance_world('g',1)
        o=self.f.offer('g','p');bid=self.f.choose('g','p',o['id'],'operation')['battle']
        # Fixture one tick before victory; earlier cycle tests run full fights.
        with self.e.transaction() as db:
            op=decode(db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(bid,)).fetchone()[0]);op._add('human','scout',op.objective);op.capture['human']=14;db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',(encode(op),bid))
        self.assertEqual(self.f.advance_battle(bid,0),'won');self.assertEqual(self.f.advance_campaign('g','p','4','continue')['stage'],'complete')

    def test_reward_overflow_rollback(self):
        self.campaign();aid=self.contact();self.f.complete_contract('g','p',self.f.offer_contract('g','p',aid)['id']);self.f.advance_campaign('g','p','4','continue')
        self.e.seed_account('reward-test-bank','credits',MAX_AMOUNT)
        self.e.transfer('fill-wallet','reward-test-bank','p','credits',MAX_AMOUNT-self.e.balance('p','credits'))
        with self.assertRaisesRegex(ValueError,'overflow'):self.f.advance_campaign('g','p','5','claim')
        self.assertEqual(self.f.campaign_view('g','p')['stage'],'complete')


class GroupTests(unittest.TestCase):
    def op(self):
        op=Operation();ids=[op._add('human','scout',(x,3)) for x in (4,5,6)]
        return op,ids

    def test_distinct_formation_and_checkpoint(self):
        op,ids=self.op();self.assertEqual(apply(op,'human',ids,'move',(10,10)),3)
        targets={op.entities[i].order[1] for i in ids};self.assertEqual(len(targets),3);self.assertTrue(all(op._distance(p,(10,10))<=1 for p in targets))
        self.assertEqual(encode(op),encode(decode(encode(op))))
        other,ids2=self.op();apply(other,'human',list(reversed(ids2)),'move',(10,10));self.assertEqual(encode(op),encode(other))

    def test_group_rejects_all_on_bad_member(self):
        op,ids=self.op();before=encode(op)
        for members in (ids+[next(e.id for e in op.entities.values() if e.side=='android')],ids+[ids[0]],ids+['human-1'],['missing'],[],ids*3):
            with self.assertRaises(ValueError):apply(op,'human',members,'move',(10,10))
            self.assertEqual(encode(op),before)

    def test_hidden_enemy_not_a_planning_oracle(self):
        a,ids=self.op();b,ids2=self.op();b._add('android','scout',(16,16));self.assertTrue(all(e.side=='human' for e in b.entities.values() if e.id in b.visible('human')))
        apply(a,'human',ids,'move',(16,16));apply(b,'human',ids2,'move',(16,16));self.assertEqual([a.entities[i].order for i in ids],[b.entities[i].order for i in ids2])

    def test_attack_requires_visibility_and_combat_capability(self):
        op,ids=self.op();enemy=op._add('android','scout',(7,3));harvester=op._add('human','harvester',(8,5));before=encode(op)
        with self.assertRaises(ValueError):apply(op,'human',ids+[harvester],'attack',enemy)
        self.assertEqual(before,encode(op));apply(op,'human',ids,'attack',enemy);self.assertTrue(all(op.entities[i].order==('attack',enemy) for i in ids))
        with self.assertRaises(ValueError):apply(op,'human',ids,'attack','android-2')

    def test_group_http_roundtrip(self):
        import json,threading
        from urllib.request import Request,urlopen
        from urllib.error import HTTPError
        from tools.operation_demo import PreviewServer
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);d=FrontierDemoSession(Path(t.name)/'db')
        with d.e.transaction() as db:
            op=decode(db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(d.battle,)).fetchone()[0]);cells=[(x,y) for x in range(2,7) for y in range(2,6) if op._free((x,y))];ids=[op._add('human','scout',p) for p in cells[:2]];db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',(encode(op),d.battle))
        target=next((x,y) for x in range(7,12) for y in range(7,12) if op._free((x,y)))
        server=PreviewServer(0,'fixture-token',d);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def call(payload):
            req=Request('http://127.0.0.1:'+str(server.server_port)+'/action',data=json.dumps(payload).encode(),headers={'X-Preview-Token':'fixture-token','Content-Type':'application/json'})
            with urlopen(req,timeout=3) as response:return json.load(response)
        try:
            p={'action':'group','units':ids,'kind':'move','target':list(target),'request_id':'group-1','revision':0}
            after=call(p);self.assertEqual(after['revision'],1);self.assertEqual(after,call(p))
            with self.assertRaises(HTTPError) as err:call({**p,'request_id':'new'})
            self.assertEqual(err.exception.code,400)
        finally:server.shutdown();thread.join(3);server.server_close()

    def test_group_budget_and_persistent_request(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);path=Path(t.name)/'db';d=FrontierDemoSession(path)
        with d.e.transaction() as db:
            op=decode(db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(d.battle,)).fetchone()[0]);cells=[(x,y) for x in range(2,8) for y in range(2,6) if op._free((x,y))];ids=[op._add('human','scout',p) for p in cells[:8]];db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',(encode(op),d.battle))
        before=d.state();target=next((x,y) for x in range(7,12) for y in range(7,12) if (x,y) not in op.blocked and op._free((x,y)))
        def payload(req,rev):return {'action':'group','units':ids,'kind':'move','target':list(target),'request_id':req,'revision':rev}
        p=payload('group-1',before['revision']);a=d.action(p);self.assertEqual(d.action(p),a)
        b=d.action(payload('group-2',a['revision']))
        with self.assertRaisesRegex(ValueError,'budget'):d.action(payload('group-3',b['revision']))
        with self.assertRaisesRegex(ValueError,'budget'):d.f.command(GALAXY,PLAYER,d.battle,'one',b['revision'],'move',ids[0],target)
        self.assertEqual(FrontierDemoSession(path,resume=True).state(),b)

if __name__=='__main__':unittest.main()
