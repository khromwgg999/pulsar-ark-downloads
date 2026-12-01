import concurrent.futures
import sqlite3
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from pulsarark_lab.economy import Economy
from pulsarark_lab.navigation import Lane
from pulsarark_lab.fleet import FleetTravel
from pulsarark_lab.galaxy import GalaxyRegistry, Rejected
from pulsarark_lab.revision import RevisionPlanner
from pulsarark_lab.merge_rehearsal import rehearse_merge

class FleetTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.e=Economy(Path(tmp.name)/'db'); self.e.seed_account('a','fuel',100)
        self.now=1000
        self.maps={'g':(Lane('A','B',1250),Lane('B','C',2250),Lane('A','C',7000)), 'h':(Lane('A','Z',1000),)}
        self.f=FleetTravel(self.e,self.maps,clock=lambda:self.now)
        self.f.register_fleet('f','a','g','A'); self.allowed={'A','B','C'}
    def launch(self, id='j', destination='C', owner='a', galaxy='g', allowed=None):
        return self.f.launch(id,'f',owner,galaxy,destination,allowed=self.allowed if allowed is None else allowed)
    def test_shortest_route(self):
        j=self.launch(); self.assertEqual((j.route,j.fuel,j.ready_ms),(('A','B','C'),4,4500)); self.assertEqual(self.e.balance('a','fuel'),96)
    def test_early_arrival(self):
        self.launch(); self.now=4499
        with self.assertRaises(ValueError): self.f.arrive('j','a','g')
        self.assertEqual(self.f.location('f','a','g'),'A')
    def test_arrival(self):
        self.launch(); self.now=4500
        self.assertEqual(self.f.arrive('j','a','g').state,'arrived'); self.assertEqual(self.f.location('f','a','g'),'C')
    def test_start_retry(self):
        first=self.launch(); self.now+=1200
        self.assertEqual(self.launch(),first); self.assertEqual(self.e.balance('a','fuel'),96)
    def test_arrival_retry(self):
        self.launch(); self.now=5000
        self.assertEqual(self.f.arrive('j','a','g'),self.f.arrive('j','a','g')); self.assertEqual(self.launch().state,'arrived')
    def test_concurrent_same_request(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: results=list(pool.map(lambda _:self.launch(),range(20)))
        self.assertTrue(all(j==results[0] for j in results)); self.assertEqual(self.e.balance('a','fuel'),96)
    def test_concurrent_distinct_request(self):
        def attempt(i):
            try: self.launch(id=f'j{i}'); return True
            except ValueError: return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: results=list(pool.map(attempt,range(20)))
        self.assertEqual(sum(results),1); self.assertEqual(self.e.balance('a','fuel'),96)
    def test_concurrent_arrival(self):
        self.launch(); self.now=4500
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: results=list(pool.map(lambda _: self.f.arrive('j','a','g'),range(20)))
        self.assertTrue(all(j.state=='arrived' for j in results)); self.assertEqual(self.e.balance('a','fuel'),96)
    def test_owner_scope(self):
        with self.assertRaises(ValueError): self.launch(owner='b')
        self.launch(); self.now=4500
        with self.assertRaises(ValueError): self.f.arrive('j','b','g')
    def test_galaxy_scope(self):
        with self.assertRaises(ValueError): self.launch(galaxy='h')
        self.launch(); self.now=4500
        with self.assertRaises(ValueError): self.f.arrive('j','a','h')
    def test_request_conflict(self):
        self.launch()
        with self.assertRaises(ValueError): self.launch(destination='B')
        self.assertEqual(self.e.balance('a','fuel'),96)
    def test_route_permission(self):
        j=self.launch(allowed={'A','C'}); self.assertEqual((j.route,j.fuel),(('A','C'),7))
    def test_hidden_destination(self):
        with self.assertRaises(ValueError): self.launch(allowed={'A','B'})
        self.assertEqual(self.e.balance('a','fuel'),100)
    def test_no_route(self):
        with self.assertRaises(ValueError): self.launch(destination='Z')
        self.assertEqual(self.e.balance('a','fuel'),100)
    def test_no_fuel(self):
        self.e.transfer('drain','a','b','fuel',98)
        with self.assertRaises(ValueError): self.launch()
        self.assertEqual(self.e.balance('a','fuel'),2)
    def test_restart_and_map_change(self):
        self.launch(); self.now=5000; restarted=FleetTravel(self.e,{},clock=lambda:self.now)
        self.assertEqual(restarted.arrive('j','a','g').route,('A','B','C')); self.assertEqual(restarted.location('f','a','g'),'C')
    def test_invalid_server_clock(self):
        self.now=True
        with self.assertRaises(ValueError): self.launch()
        self.assertEqual(self.e.balance('a','fuel'),100)
    def test_invalid_map(self):
        for lanes in ((Lane('A','B',False),),(Lane('A','A',1),),(Lane('','B',1),),()):
            with self.subTest(lanes=lanes),self.assertRaises(ValueError): FleetTravel(self.e,{'g':lanes})
    def test_same_destination(self):
        with self.assertRaises(ValueError): self.launch(destination='A')
    def test_failure_after_debit_rolls_back(self):
        with self.e.transaction() as db: db.execute("CREATE TRIGGER reject_journey BEFORE INSERT ON journeys BEGIN SELECT RAISE(ABORT,'test fault'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.launch()
        self.assertEqual(self.e.balance('a','fuel'),100)
    def test_failure_after_move_rolls_back(self):
        self.launch(); self.now=4500
        with self.e.transaction() as db: db.execute("CREATE TRIGGER reject_arrival BEFORE UPDATE ON journeys BEGIN SELECT RAISE(ABORT,'test fault'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.f.arrive('j','a','g')
        self.assertEqual(self.f.location('f','a','g'),'A')

class MergeRehearsalTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'registry.db'; self.r=GalaxyRegistry(self.path)
        self.r.add_galaxy('A','v1'); self.r.add_galaxy('B','v1'); self.p=RevisionPlanner(self.r)
    def populate(self, a, b):
        for g,n in [('A',a),('B',b)]:
            for i in range(n):
                self.r.reserve(g,f'{g}{i}')
                if i%2==0: self.r.occupy(g,f'{g}{i}')
    def test_full_merge(self):
        self.populate(43,57); r=rehearse_merge(self.path,self.p.plan('A','B'))
        self.assertEqual((r.transferred,r.combined,r.remaining,r.reserved,r.occupied,r.source_state),(43,100,0,49,51,'retired'))
        self.assertEqual(self.r.counts('A'),(21,22)); self.assertEqual(self.r.counts('B'),(28,29))
    def test_source_file_unchanged(self):
        self.populate(4,5); plan=self.p.plan('A','B'); before=self.path.read_bytes()
        rehearse_merge(self.path,plan); self.assertEqual(before,self.path.read_bytes()); self.assertTrue(self.p.revalidate(plan))
    def test_over_capacity(self):
        self.populate(51,50)
        with self.assertRaises(Rejected): rehearse_merge(self.path,self.p.plan('A','B'))
    def test_duplicate_player(self):
        self.r.reserve('A','x'); self.r.reserve('B','x')
        with self.assertRaises(Rejected): rehearse_merge(self.path,self.p.plan('A','B'))
    def test_stale_plan(self):
        self.populate(1,1); plan=self.p.plan('A','B'); self.r.reserve('A','new')
        with self.assertRaises(Rejected): rehearse_merge(self.path,plan)
    def test_aba(self):
        plan=self.p.plan('A','B'); self.r.reserve('A','tmp'); self.r.cancel_reservation('A','tmp')
        with self.assertRaises(Rejected): rehearse_merge(self.path,plan)
    def test_forged_hash(self):
        plan=self.p.plan('A','B'); plan=replace(plan,plan=replace(plan.plan,fingerprint='fake'))
        with self.assertRaises(Rejected): rehearse_merge(self.path,plan)
    def test_ruleset_mismatch(self):
        self.r.add_galaxy('C','v2')
        with self.assertRaises(Rejected): rehearse_merge(self.path,self.p.plan('A','C'))
    def test_missing_database_no_creation(self):
        path=self.path.with_name('missing.db')
        with self.assertRaises(sqlite3.OperationalError): rehearse_merge(path,self.p.plan('A','B'))
        self.assertFalse(path.exists())
    def test_fault_in_copy_no_source_changes(self):
        self.populate(1,2)
        with self.r._transaction(True) as db: db.execute("CREATE TRIGGER test_fail BEFORE UPDATE OF galaxy ON seats BEGIN SELECT RAISE(ABORT,'injected error'); END")
        before=self.path.read_bytes()
        with self.assertRaises(sqlite3.IntegrityError): rehearse_merge(self.path,self.p.plan('A','B'))
        self.assertEqual(before,self.path.read_bytes())

class SchemaTests(unittest.TestCase):
    def test_schema_atomicity(self):
        with tempfile.TemporaryDirectory() as d:
            e=Economy(Path(d)/'db')
            with self.assertRaises(sqlite3.OperationalError): e.install_schema('CREATE TABLE partial(x); THIS IS INVALID;')
            with e.transaction() as db: self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='partial'").fetchone())
    def test_schema_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'db'; e=Economy(path); e.seed_account('a','ore',20)
            self.assertEqual(Economy(path).balance('a','ore'),20)
