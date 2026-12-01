import concurrent.futures
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.lifecycle import GalaxyLifecycle, DAY_SECONDS, EARLIEST, TARGET
from pulsarark_lab.galaxy import Rejected
from pulsarark_lab.universe import MIN_GALAXY_SYSTEMS, export_galaxy, generate_system

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'db'; self.now=1_800_000_000
        self.service=GalaxyLifecycle(self.path,clock=lambda:self.now)
        self.start=self.now
        self.a=self.service.launch('A','v1'); self.b=self.service.launch('B','v1',360)
    def plan(self): return self.service.plan('A','B')
    def test_default_and_larger_catalog(self):
        self.assertEqual(MIN_GALAXY_SYSTEMS,300)
        self.assertEqual((self.a.systems,self.b.systems),(300,360))
        a=export_galaxy(self.a.seed,self.a.systems); b=export_galaxy(self.b.seed,self.b.systems)
        ids={s['id'] for s in a['systems']+b['systems']}
        self.assertEqual(len(ids),660)
        self.assertEqual(self.plan().expected_systems,660)
    def test_minimum_enforced(self):
        for count in (0,1,299,300.0,True,1000001):
            with self.subTest(count=count):
                with self.assertRaises(ValueError): self.service.launch('C','v1',count)
                with self.assertRaises(ValueError): self.service.exploration.register_world('C','seed',count)
                with self.assertRaises(ValueError): export_galaxy('seed',count)
        with self.assertRaises(Rejected): self.service.registry.counts('C')
    def test_raw_insert_rejects_small(self):
        with self.service.registry._transaction(True) as db:
            with self.assertRaises(sqlite3.IntegrityError): db.execute('INSERT INTO discovery_worlds VALUES(?,?,?,?)',('C','c',299,1))
    def test_world_immutable_and_launch_retry(self):
        self.now+=10
        self.assertEqual(self.service.launch('A','v1'),self.a)
        with self.assertRaises(Rejected): self.service.launch('A','v1',301)
        with self.assertRaises(Rejected): self.service.launch('A','v2')
        with self.service.registry._transaction(True) as db:
            with self.assertRaises(sqlite3.IntegrityError): db.execute("UPDATE discovery_worlds SET count=299 WHERE galaxy='A'")
            with self.assertRaises(sqlite3.IntegrityError): db.execute("UPDATE galaxy_lifecycle SET launched_at=0 WHERE galaxy='A'")
    def test_launch_atomic_failure(self):
        with self.service.registry._transaction(True) as db:
            db.execute("CREATE TRIGGER test_fail BEFORE INSERT ON galaxy_lifecycle WHEN NEW.galaxy='C' BEGIN SELECT RAISE(ABORT,'test fault'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.service.launch('C','v1')
        with self.service.registry._transaction(False) as db:
            for table,column in [('galaxies','id'),('galaxy_revision','galaxy'),('discovery_worlds','galaxy'),('galaxy_lifecycle','galaxy')]:
                self.assertIsNone(db.execute(f'SELECT 1 FROM {table} WHERE {column}=?',('C',)).fetchone())
    def test_concurrent_launch_retry(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _:self.service.launch('C','v1'),range(16)))
        self.assertTrue(all(x==results[0] for x in results))
    def test_before_window(self):
        self.now=self.start+EARLIEST-1
        p=self.plan(); self.assertEqual(p.phase,'too_early'); self.assertFalse(p.passes_preflight)
        self.assertEqual(p.earliest_at,self.start+EARLIEST)
        with self.assertRaises(Rejected): self.service.rehearse(p)
    def test_at_30_days(self):
        self.now=self.start+EARLIEST; p=self.plan()
        self.assertEqual(p.phase,'window'); self.assertTrue(p.passes_preflight)
    def test_at_60_days(self):
        self.now=self.start+TARGET-1; self.assertEqual(self.plan().phase,'window')
        self.now+=1; p=self.plan(); self.assertEqual(p.phase,'overdue'); self.assertTrue(p.passes_preflight)
    def test_both_worlds_age(self):
        self.now=self.start+45*DAY_SECONDS; c=self.service.launch('C','v1')
        self.now=self.start+60*DAY_SECONDS; p=self.service.plan('A','C')
        self.assertEqual(p.earliest_at,c.launched_at+EARLIEST); self.assertFalse(p.passes_preflight)
        self.now=c.launched_at+EARLIEST; self.assertTrue(self.service.plan('A','C').passes_preflight)
    def test_overdue_capacity(self):
        self.now=self.start+100*DAY_SECONDS
        for i in range(51): self.service.registry.reserve('A',f'a{i}')
        for i in range(50): self.service.registry.reserve('B',f'b{i}')
        p=self.plan(); self.assertEqual(p.phase,'overdue'); self.assertIn('capacity exceeded',p.blockers)
        with self.assertRaises(Rejected): self.service.rehearse(p)
    def test_age_does_not_override_rules(self):
        self.service.launch('C','v2'); self.now+=TARGET
        p=self.service.plan('A','C'); self.assertIn('ruleset mismatch',p.blockers)
    def test_exact_capacity_rehearsal(self):
        for i in range(48): self.service.registry.reserve('A',f'a{i}')
        for i in range(52): self.service.registry.reserve('B',f'b{i}')
        self.now+=EARLIEST; p=self.plan(); before=self.path.read_bytes()
        r=self.service.rehearse(p)
        self.assertEqual((r.combined,r.remaining),(100,0)); self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(self.plan().expected_systems,660)
    def test_stale_plan_membership(self):
        self.now+=EARLIEST; p=self.plan(); self.service.registry.reserve('A','a1')
        with self.assertRaises(Rejected): self.service.rehearse(p)
    def test_clock_rollback(self):
        self.now+=EARLIEST; p=self.plan(); self.now-=1
        with self.assertRaises(Rejected): self.service.rehearse(p)
    def test_passes_as_window_ages(self):
        self.now+=EARLIEST; p=self.plan(); self.now=self.start+TARGET
        self.assertEqual(self.service.rehearse(p).combined,0)
    def test_invalid_clock(self):
        self.now=True
        with self.assertRaises(Rejected): self.plan()
    def test_legacy_requires_verified_timestamp(self):
        self.service.registry.add_galaxy('C','v1'); self.service.exploration.register_world('C','c',300)
        self.now+=TARGET
        self.assertFalse(self.service.plan('A','C').passes_preflight)
        with self.assertRaises(Rejected): self.service.launch('C','v1')
        w=self.service.register_existing_launch('C',self.start)
        self.assertEqual(w.systems,300); self.assertTrue(self.service.plan('A','C').passes_preflight)
        with self.assertRaises(Rejected): self.service.register_existing_launch('C',self.start+1)
    def test_same_seed_collision(self):
        self.service.registry.add_galaxy('C','v1'); self.service.exploration.register_world('C',self.a.seed,300)
        self.service.register_existing_launch('C',self.start); self.now+=TARGET
        p=self.service.plan('A','C'); self.assertIsNone(p.expected_systems); self.assertFalse(p.passes_preflight)
    def test_legacy_small_preserved_blocked(self):
        # Simulate the old schema, before the additive INSERT protection.
        self.service.registry.add_galaxy('C','v1')
        with self.service.registry._transaction(True) as db:
            db.execute('DROP TRIGGER discovery_world_min_insert')
            db.execute('INSERT INTO discovery_worlds VALUES(?,?,?,?)',('C','old',256,1))
        self.service=GalaxyLifecycle(self.path,clock=lambda:self.now)
        self.service.register_existing_launch('C',self.start); self.now+=TARGET
        p=self.service.plan('A','C'); self.assertFalse(p.passes_preflight); self.assertEqual(p.target.systems,256)
        self.assertEqual(self.service.exploration.record_scan('C','p',255).object_id,generate_system('old',255).id)
    def test_append_only_expansion_preserves_progress(self):
        self.service.registry.add_galaxy('C','v1')
        with self.service.registry._transaction(True) as db:
            db.execute('DROP TRIGGER discovery_world_min_insert')
            db.execute('INSERT INTO discovery_worlds VALUES(?,?,?,?)',('C','old',256,1))
        self.service=GalaxyLifecycle(self.path,clock=lambda:self.now)
        self.service.register_existing_launch('C',self.start)
        original=self.service.exploration.record_scan('C','p',255)
        self.now+=TARGET
        self.assertFalse(self.service.plan('A','C').passes_preflight)
        self.assertEqual(self.service.exploration.expand_world('C',300),300)
        self.assertEqual(self.service.exploration.known('C','p'),(original.object_id,))
        self.assertEqual(self.service.exploration.record_scan('C','p',299).object_id,generate_system('old',299).id)
        self.assertTrue(self.service.plan('A','C').passes_preflight)
        with self.assertRaises(ValueError): self.service.exploration.expand_world('C',299)
        self.service.exploration.expand_world('C',350)
        with self.assertRaises(ValueError): self.service.exploration.expand_world('C',300)
    def test_expansion_invalidates_plan(self):
        self.now+=TARGET; p=self.plan()
        self.service.exploration.expand_world('A',320)
        with self.assertRaises(Rejected): self.service.rehearse(p)
        self.assertEqual(self.plan().expected_systems,680)
    def test_candidate_ranking_and_limits(self):
        self.now+=10*DAY_SECONDS; self.service.launch('C','v1')
        self.service.launch('D','v2'); self.now=self.start+TARGET
        self.assertEqual([(p.source.galaxy,p.target.galaxy) for p in self.service.candidate_pairs()], [('A','B'),('A','C'),('B','C')])
        self.assertEqual(len(self.service.candidate_pairs(1)),1)
        for bad in (0,True,101):
            with self.assertRaises(Rejected): self.service.candidate_pairs(bad)
    def test_candidate_before_window(self):
        self.now=self.start+EARLIEST-1
        self.assertEqual(self.service.candidate_pairs(),())
    def test_persistence_restart(self):
        self.now+=EARLIEST
        restarted=GalaxyLifecycle(self.path,clock=lambda:self.now)
        self.assertEqual(restarted.plan('A','B'),self.plan())
    def test_preview_catalog_preserves_existing_ids(self):
        path=Path(__file__).resolve().parents[1]/'godot_addon/pulsarark_visuals/demo_galaxy.json'
        data=json.loads(path.read_text()); self.assertEqual(len(data['systems']),300)
        self.assertEqual([x['id'] for x in data['systems'][:256]],[generate_system(data['seed'],i).id for i in range(256)])

if __name__=='__main__': unittest.main()
