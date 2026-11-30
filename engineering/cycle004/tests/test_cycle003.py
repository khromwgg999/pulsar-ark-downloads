import concurrent.futures
import json
import math
import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.universe import generate_system, export_galaxy
from pulsarark_lab.orbits import Orbit, SOLAR_MASS_KG
from pulsarark_lab.navigation import Lane, shortest_route
from pulsarark_lab.replication import Entity, snapshot, delta, SpatialIndex
from pulsarark_lab.economy import Economy, MAX_AMOUNT
from pulsarark_lab.galaxy import GalaxyRegistry
from pulsarark_lab.revision import RevisionPlanner

class UniverseTests(unittest.TestCase):
    def test_reproducibility(self):
        a=export_galaxy('Ark-01',300)
        self.assertEqual(a,export_galaxy('Ark-01',300))
        self.assertNotEqual(a,export_galaxy('Ark-02',300))
        json.dumps(a)
    def test_thousand_systems(self):
        systems=[generate_system('pulsar',i) for i in range(1000)]
        self.assertEqual(len({s.id for s in systems}),1000)
        planets=[p for s in systems for p in s.planets]
        self.assertEqual(len({p.id for p in planets}),len(planets))
        for s in systems:
            self.assertTrue(2<=len(s.planets)<=8)
            self.assertGreater(s.star_mass_milli_solar,0)
            for a,b in zip(s.planets,s.planets[1:]):
                self.assertLess(a.orbit_km*(1+a.eccentricity_ppm/1e6),b.orbit_km*(1-b.eccentricity_ppm/1e6))
            for p in s.planets:
                self.assertTrue(1<=p.resource_index<=100)
    def test_stable_index(self):
        self.assertEqual(generate_system('seed',15),generate_system('seed',15))
        self.assertNotEqual(generate_system('seed',15),generate_system('seed',16))
    def test_bad_inputs(self):
        for seed,index in [('',0),('x',-1),('x',True),('x',1000000),('x'*129,0)]:
            with self.subTest(seed=seed,index=index),self.assertRaises(ValueError):
                generate_system(seed,index)
        for count in (0,-1,299,10001,True):
            with self.assertRaises(ValueError): export_galaxy('seed',count)

class OrbitTests(unittest.TestCase):
    def test_earth_approximation(self):
        o=Orbit(149597870700.0,0.0167,SOLAR_MASS_KG)
        self.assertAlmostEqual(o.period/86400,365.25,delta=0.1)
    def test_circular_quarter(self):
        o=Orbit(1e8,0,1e28)
        x,y=o.position(o.period/4)
        self.assertAlmostEqual(x,0,delta=1e-5)
        self.assertAlmostEqual(y,1e8,delta=1e-5)
    def test_peri_apo(self):
        o=Orbit(1e8,0.8,1e28)
        self.assertAlmostEqual(math.hypot(*o.position(0)),2e7,delta=1e-4)
        self.assertAlmostEqual(math.hypot(*o.position(o.period/2)),1.8e8,delta=1e-4)
    def test_kepler_residual(self):
        for e in (0,0.4,0.9,0.99999):
            o=Orbit(1e10,e,1e30)
            for f in (0,0.00001,0.25,0.5,0.99999):
                E=o.eccentric_anomaly(o.period*f)
                self.assertAlmostEqual(E-e*math.sin(E),math.tau*f,delta=1e-12)
    def test_periodic_and_negative_time(self):
        o=Orbit(1e8,0.1,1e28,0.35)
        for a,b in zip(o.position(-0.2*o.period),o.position(0.8*o.period)):
            self.assertAlmostEqual(a,b,delta=1e-5)
    def test_invalid(self):
        for a,e,m in ((0,0,1e30),(1e8,-0.01,1e30),(1e8,1,1e30),(1e8,0,0),(math.inf,0,1e30)):
            with self.assertRaises(ValueError): Orbit(a,e,m)
        with self.assertRaises(ValueError): Orbit(1e8,0,1e30).position(math.nan)

class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.lanes=[Lane('A','B',5),Lane('B','C',5),Lane('A','C',20),Lane('A','D',1),Lane('D','C',1,False)]
    def test_minimum_cost(self): self.assertEqual(shortest_route(self.lanes,'A','C'),(10,('A','B','C')))
    def test_hidden_nodes(self): self.assertEqual(shortest_route(self.lanes,'A','C',allowed={'A','C'}),(20,('A','C')))
    def test_unreachable(self): self.assertIsNone(shortest_route(self.lanes,'C','A'))
    def test_same(self): self.assertEqual(shortest_route(self.lanes,'A','A'),(0,('A',)))
    def test_no_hidden_endpoint(self): self.assertIsNone(shortest_route(self.lanes,'A','A',allowed={'C'}))
    def test_invalid_cost(self):
        for cost in (-1,0,True,1.1):
            with self.assertRaises(ValueError): shortest_route([Lane('A','B',cost)],'A','B')
    def test_stable_tie(self):
        ls=[Lane('A','C',1),Lane('A','B',1),Lane('C','D',1),Lane('B','D',1)]
        self.assertEqual(shortest_route(ls,'A','D'),shortest_route(reversed(ls),'A','D'))

class ReplicationTests(unittest.TestCase):
    def setUp(self):
        self.entities=[Entity('near','G',(3,4,0),1,'ship'),Entity('far','G',(8,8,0),1,'ship'),Entity('hidden','G',(0,0,0),1,'station',frozenset({'other'})),Entity('othergal','Q',(0,0,0),1,'planet'),Entity('mine','G',(0,0,0),1,'ship',frozenset({'me'}))]
    def snap(self,entities=None,tick=1,**kw):
        args=dict(player='me',galaxy='G',position=(0,0,0),radius=5,tick=tick); args.update(kw)
        return snapshot(self.entities if entities is None else entities,**args)
    def test_scope_and_radius(self):
        s=self.snap(); self.assertEqual([e.id for e in s.visible],['mine','near']); self.assertIsNone(s.visible[0].audience)
    def test_budget(self): self.assertEqual([e.id for e in self.snap(limit=1).visible],['mine'])
    def test_removal_from_aoi(self):
        d=delta(self.snap(),self.snap(tick=2,position=(100,100,100)))
        self.assertEqual(d['remove'],('mine','near')); self.assertFalse(d['upsert'])
    def test_acl_revocation(self):
        entities=[Entity('mine','G',(0,0,0),1,'ship',frozenset({'other'}))]
        self.assertIn('mine',delta(self.snap(),self.snap(entities,tick=2))['remove'])
    def test_updated_object(self):
        old=self.snap(); new=self.snap([Entity('near','G',(3,4,0),2,'ship')],tick=2)
        self.assertEqual([e.id for e in delta(old,new)['upsert']],['near'])
    def test_tick_order(self):
        with self.assertRaises(ValueError): delta(self.snap(),self.snap())
    def test_cross_viewer_rejected(self):
        with self.assertRaises(ValueError): delta(self.snap(),self.snap(tick=2,player='other'))
    def test_cross_world_rejected(self):
        with self.assertRaises(ValueError): delta(self.snap(),self.snap(tick=2,galaxy='Q'))
    def test_grid_matches_reference(self):
        entities=[Entity(str(i),'G' if i%7 else 'Q',((i*37)%600-300,(i*17)%700-350,(i*91)%800-400),1,'ship',None if i%3 else frozenset({'other'})) for i in range(2000)]
        grid=SpatialIndex(entities,cell_size=50)
        for p in ((0,0,0),(-150,-100,0),(300,350,400)):
            for radius in (0,25,100,99999):
                opts=dict(player='me',galaxy='G',position=p,radius=radius,tick=5,limit=80)
                self.assertEqual(snapshot(entities,**opts),grid.query(**opts))
    def test_duplicate(self):
        with self.assertRaises(ValueError): self.snap(self.entities+self.entities)

class EconomyTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.e=Economy(Path(tmp.name)/'economy.db'); self.e.seed_account('a','ore',100)
    def test_conservation(self):
        self.assertEqual(self.e.transfer('1','a','b','ore',40),'applied')
        self.assertEqual((self.e.balance('a','ore'),self.e.balance('b','ore')),(60,40))
    def test_retry(self):
        self.e.transfer('1','a','b','ore',40)
        self.assertEqual(self.e.transfer('1','a','b','ore',40),'already_applied')
        self.assertEqual(self.e.balance('a','ore'),60)
    def test_conflicting_retry(self):
        self.e.transfer('1','a','b','ore',40)
        with self.assertRaises(ValueError): self.e.transfer('1','a','c','ore',40)
    def test_reject_insufficient(self):
        with self.assertRaises(ValueError): self.e.transfer('1','a','b','ore',101)
        self.assertEqual((self.e.balance('a','ore'),self.e.balance('b','ore')),(100,0))
    def test_invalid(self):
        for x in (0,-1,1.2,True,MAX_AMOUNT+1):
            with self.assertRaises(ValueError): self.e.transfer('1','a','b','ore',x)
        with self.assertRaises(ValueError): self.e.transfer('1','a','a','ore',1)
    def test_overflow(self):
        self.e.seed_account('b','ore',MAX_AMOUNT)
        with self.assertRaises(ValueError): self.e.transfer('1','a','b','ore',1)
        self.assertEqual(self.e.balance('a','ore'),100)
    def test_concurrent_spending(self):
        def spend(i):
            try: self.e.transfer(str(i),'a','b','ore',1); return 1
            except ValueError: return 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
            total=sum(ex.map(spend,range(120)))
        self.assertEqual(total,100); self.assertEqual(self.e.balance('b','ore'),100)
    def test_concurrent_idempotency(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            outcomes=list(ex.map(lambda _:self.e.transfer('same','a','b','ore',10),range(16)))
        self.assertEqual(outcomes.count('applied'),1); self.assertEqual(self.e.balance('b','ore'),10)

class RevisionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.r=GalaxyRegistry(Path(tmp.name)/'reg.db'); self.r.add_galaxy('A','v1'); self.r.add_galaxy('B','v1'); self.p=RevisionPlanner(self.r)
    def test_aba(self):
        before=self.p.plan('A','B'); self.r.reserve('A','x'); self.r.cancel_reservation('A','x')
        self.assertEqual(before.plan,self.p.plan('A','B').plan); self.assertFalse(self.p.revalidate(before))
    def test_unchanged(self): self.assertTrue(self.p.revalidate(self.p.plan('A','B')))
    def test_reinstall(self):
        self.r.reserve('A','x'); a=self.p.plan('A','B'); b=RevisionPlanner(self.r).plan('A','B'); self.assertEqual(a,b)
    def test_other_world_unchanged(self):
        a=self.p.plan('A','B'); self.r.add_galaxy('C','v1'); self.r.reserve('C','x'); self.assertTrue(self.p.revalidate(a))
    def test_rules_aba(self):
        a=self.p.plan('A','B')
        with self.r._transaction(True) as db:
            db.execute("UPDATE galaxies SET state='frozen' WHERE id='A'"); db.execute("UPDATE galaxies SET state='open' WHERE id='A'")
        self.assertFalse(self.p.revalidate(a))
