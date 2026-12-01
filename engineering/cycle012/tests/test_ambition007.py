import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from pulsarark_lab.living_world import populate,advance,Android
from pulsarark_lab.ship_systems import fit_ship,simulate
from pulsarark_lab.celestial_profiles import profile_for,system_profiles,catalogue,PROFILES
from pulsarark_lab.universe import generate_system
from pulsarark_lab.expeditions import Expeditions,campaign_for
from pulsarark_lab.economy import Economy,MAX_AMOUNT
from pulsarark_lab.planetary_operations import Operation

class AndroidTests(unittest.TestCase):
    def test_long_run(self):
        results=[]
        for a in populate('galaxy',16):
            b=a
            for _ in range(60):b,action=advance(b)
            self.assertGreater(b.tech,0);self.assertGreater(b.colonies,1);self.assertGreater(b.fleet,1)
            self.assertLessEqual(b.fleet,8*b.colonies-2);self.assertGreaterEqual(b.ore,0)
            results.append((b.tech,b.fleet,b.colonies))
        self.assertGreater(len(set(results)),1)
    def test_legacy_recovery(self):
        a=Android('old','guardian',ore=0,fleet=100)
        for _ in range(500):a,action=advance(a)
        self.assertGreater(a.tech,0);self.assertLessEqual(a.fleet,8*a.colonies-2)
    def test_determinism(self):
        a=populate('g',1)[0];self.assertEqual(advance(a),advance(a))

class ShipTests(unittest.TestCase):
    def setUp(self):self.fit=fit_ship('ark-scout',('core-I','drive-I','radiator-I','scanner','shield'))
    def test_priority(self):
        x=simulate(self.fit,0);self.assertEqual(x.generation,45);self.assertEqual(x.powered,(0,1,2,3));self.assertEqual(x.offline,(4,));self.assertLessEqual(x.consumption,x.generation)
    def test_lost_core(self):
        x=simulate(self.fit,10,frozenset({0}));self.assertEqual(x.generation,0);self.assertEqual(x.powered,());self.assertEqual(x.offline,(0,1,2,3,4))
    def test_thermal_limit(self):
        f=fit_ship('ark-industrial',('core-II','drive-II',None,'scanner','shield','salvage'))
        self.assertTrue(simulate(f,100).overheated);x=simulate(f,110);self.assertNotIn(4,x.powered);self.assertNotIn(5,x.powered)
    def test_bad_fits(self):
        for ids in ((None,'drive-I',None,None,None),('core-I','scanner',None,None,None),('core-II','drive-II','radiator-II','shield','shield')):
            with self.assertRaises(ValueError):fit_ship('ark-scout',ids)
    def test_bad_heat(self):
        for t in (-1,999,True):
            with self.assertRaises(ValueError):simulate(self.fit,t)

class Bodies(unittest.TestCase):
    def test_all_families(self):
        for f in PROFILES:
            p=profile_for('world-'+f,f);self.assertEqual(p,profile_for('world-'+f,f));self.assertEqual(p.material.family,f)
        self.assertEqual(profile_for('g','gas').operations,'orbital');self.assertEqual(profile_for('m','magnetar').hazard_grade,5)
    def test_existing_ids(self):
        s=generate_system('g',0);p=system_profiles(s);self.assertEqual([x.body_id for x in p],[s.id+'-star']+[x.id for x in s.planets]);self.assertEqual(s,generate_system('g',0))
    def test_catalogue(self):
        c=catalogue('g',300);self.assertEqual(len(c['systems']),300);b=[p for s in c['systems'] for p in s['bodies']];self.assertEqual(len(b),len({p['material']['id'] for p in b}));self.assertEqual(len(b),len({p['body_id'] for p in b}))
        with self.assertRaises(ValueError):catalogue('g',299)

class ExpeditionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.e=Economy(Path(tmp.name)/'db');self.x=Expeditions(self.e);self.c=campaign_for(profile_for('g-planet','rocky'));self.x.offer('p','g',self.c)
    def event(self,event,kind,body='g-planet'):
        return self.x.record('p','g',self.c.id,event,kind,body)
    def finish(self,alternate=False):self.event('scan','scan');self.event('do',self.c.alternate if alternate else self.c.objective)
    def test_branches(self):
        self.assertEqual(self.event('scan','scan'),'choice');self.assertEqual(self.event('do',self.c.alternate),'complete:'+self.c.alternate);self.assertTrue(self.x.claim('p','g',self.c.id));self.assertFalse(self.x.claim('p','g',self.c.id));self.assertEqual(self.e.balance('p','credits'),self.c.reward)
    def test_wrong_target(self):
        with self.assertRaises(ValueError):self.event('scan','scan','other')
        with self.assertRaises(ValueError):self.event('do',self.c.objective)
        with self.assertRaises(ValueError):self.x.claim('p','g',self.c.id)
    def test_event_idempotency(self):
        self.event('scan','scan');self.assertEqual(self.event('scan','scan'),'already_applied')
        with self.assertRaises(ValueError):self.event('scan',self.c.objective)
    def test_persistence(self):
        self.finish();x=Expeditions(self.e);self.assertEqual(x.offer('p','g',self.c),'complete:'+self.c.objective);self.assertTrue(x.claim('p','g',self.c.id))
    def test_conflict(self):
        with self.assertRaises(ValueError):self.x.offer('p','g',replace(self.c,reward=999))
    def test_concurrent_claim(self):
        self.finish()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:res=list(ex.map(lambda _:self.x.claim('p','g',self.c.id),range(16)))
        self.assertEqual(sum(res),1);self.assertEqual(self.e.balance('p','credits'),self.c.reward)
    def test_overflow(self):
        self.e.seed_account('p','credits',MAX_AMOUNT);self.finish()
        with self.assertRaises(ValueError):self.x.claim('p','g',self.c.id)
        self.assertEqual(self.e.balance('p','credits'),MAX_AMOUNT)

class OperationTests(unittest.TestCase):
    def setUp(self):self.b=Operation()
    def base(self):
        self.b.build('human','generator',(2,1));self.b.build('human','refinery',(2,2));return self.b.build('human','factory',(1,2))
    def unit(self,kind='scout'):
        f=self.base();self.b.train('human',f,kind)
        for i in range(4):self.b.step()
        return next(e for e in self.b.entities.values() if e.side=='human' and e.kind==kind)
    def test_build_constraints(self):
        for p in ((19,19),(1,1),(3,3)):
            with self.assertRaises(ValueError):self.b.build('human','factory',p)
        f=self.base();self.assertEqual(self.b.energy('human'),(25,13));self.assertEqual(self.b.credits['human'],75)
        with self.assertRaises(ValueError):self.b.train('android',f,'scout')
    def test_fog(self):
        self.assertEqual(len(self.b.view('human')['entities']),1);self.assertEqual(len(self.b.view('android')['entities']),1)
    def test_power_outage(self):
        f=self.base();self.b.train('human',f,'scout');uid=next(e.id for e in self.b.entities.values() if e.kind=='generator');del self.b.entities[uid]
        for _ in range(5):self.b.step()
        self.assertFalse(any(e.kind=='scout' for e in self.b.entities.values()));self.assertFalse(self.b.powered('human'))
    def test_harvest_finite(self):
        u=self.unit('harvester');self.b.deposits[(3,3)]=7;before=self.b.credits['human'];self.b.command('human',u.id,'harvest',(3,3))
        for _ in range(20):self.b.step()
        self.assertEqual(self.b.deposits[(3,3)],0);self.assertEqual(self.b.credits['human'],before+7)
    def test_no_instant_attack(self):
        u=self.unit();enemy=self.b._add('android','scout',(u.pos[0]+1,u.pos[1]));hp=self.b.entities[enemy].hp
        for _ in range(30):self.b.command('human',u.id,'attack',enemy)
        self.assertEqual(self.b.entities[enemy].hp,hp);self.b.step();self.assertEqual(self.b.entities[enemy].hp,hp-8);self.b.step();self.assertEqual(self.b.entities[enemy].hp,hp-8)
    def test_no_hidden_target(self):
        u=self.unit();hq=next(e.id for e in self.b.entities.values() if e.side=='android')
        with self.assertRaises(ValueError):self.b.command('human',u.id,'attack',hq)
    def test_capture(self):
        u=self.unit();self.b.command('human',u.id,'move',self.b.objective)
        for _ in range(60):self.b.step()
        self.assertEqual(self.b.winner,'human')
    def test_ai_full_loop(self):
        for _ in range(120):
            if self.b.winner:break
            self.b.android_turn();self.b.step()
        self.assertEqual(self.b.winner,'android');self.assertLess(self.b.deposits[(20,20)],180);self.assertGreater(self.b.tick,15)
    def test_route_around_wall(self):
        self.b=Operation(blocked=((4,2),(4,3),(4,4),(4,5)));u=self.unit();self.b.command('human',u.id,'move',(6,3))
        for _ in range(25):self.b.step();self.assertNotIn(u.pos,self.b.blocked)
        self.assertEqual(u.pos,(6,3))
