import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.economy import Economy, MAX_AMOUNT
from pulsarark_lab.production import Recipe, Production
from pulsarark_lab.exploration import Exploration

class ProductionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.e=Economy(Path(tmp.name)/'economy.db'); self.e.seed_account('a','ore',100)
        self.now=1000
        self.r=Recipe('refine-v1',500,(('ore',10),),(('alloy',3),))
        self.p=Production(self.e,[self.r],clock=lambda:self.now,max_active=2)
    def test_cost_and_completion(self):
        self.assertEqual(self.p.start('j','a','refine-v1'),(1500,'pending')); self.assertEqual(self.e.balance('a','ore'),90)
        with self.assertRaises(ValueError): self.p.claim('j','a')
        self.now=1500; self.assertEqual(self.p.claim('j','a'),'claimed'); self.assertEqual(self.e.balance('a','alloy'),3)
    def test_retry_start(self):
        self.p.start('j','a','refine-v1'); self.now=1100
        self.assertEqual(self.p.start('j','a','refine-v1'),(1500,'pending')); self.assertEqual(self.e.balance('a','ore'),90)
    def test_wrong_owner(self):
        self.p.start('j','a','refine-v1'); self.now=1500
        with self.assertRaises(ValueError): self.p.claim('j','b')
        with self.assertRaises(ValueError): self.p.start('j','b','refine-v1')
    def test_queue_limit(self):
        self.p.start('j1','a','refine-v1'); self.p.start('j2','a','refine-v1')
        with self.assertRaises(ValueError): self.p.start('j3','a','refine-v1')
        self.assertEqual(self.e.balance('a','ore'),80)
        self.now=1500; self.p.claim('j1','a'); self.p.start('j3','a','refine-v1')
    def test_output_overflow(self):
        self.e.seed_account('a','alloy',MAX_AMOUNT); self.p.start('j','a','refine-v1'); self.now=1500
        with self.assertRaises(ValueError): self.p.claim('j','a')
        self.assertEqual(self.p.start('j','a','refine-v1')[1],'pending')
        self.e.transfer('drain','a','b','alloy',3); self.assertEqual(self.p.claim('j','a'),'claimed')
    def test_frozen_recipe(self):
        self.p.start('j','a','refine-v1'); self.now=1500
        new=Production(self.e,[Recipe('refine-v1',10000,(('ore',100),),(('alloy',1),))],clock=lambda:self.now)
        new.claim('j','a'); self.assertEqual(self.e.balance('a','alloy'),3)
    def test_concurrent_claim(self):
        self.p.start('j','a','refine-v1'); self.now=1500
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex: results=list(ex.map(lambda _:self.p.claim('j','a'),range(16)))
        self.assertEqual(results.count('claimed'),1); self.assertEqual(self.e.balance('a','alloy'),3)
    def test_invalid_recipe(self):
        for inputs in ((('ore',0),),(('ore',-1),),(('ore',True),),(('ore',1),('ore',2))):
            with self.assertRaises(ValueError): Recipe('bad',500,inputs,(('alloy',1),))
        with self.assertRaises(ValueError): Recipe('bad',0,(('ore',1),),(('alloy',1),))
    def test_insufficient_atomic(self):
        p=Production(self.e,[Recipe('complex',100,(('ore',10),('energy',1)),(('alloy',2),))],clock=lambda:self.now)
        with self.assertRaises(ValueError): p.start('j','a','complex')
        self.assertEqual(self.e.balance('a','ore'),100)
    def test_persistence(self):
        self.p.start('j','a','refine-v1'); self.now=1500
        self.assertEqual(Production(self.e,[],clock=lambda:self.now).claim('j','a'),'claimed')

class ExplorationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.x=Exploration(Economy(Path(tmp.name)/'db')); self.x.register_world('A','seed',300)
    def test_first_and_retry(self):
        a=self.x.record_scan('A','p1',0); b=self.x.record_scan('A','p1',0); c=self.x.record_scan('A','p2',0)
        self.assertTrue(a.first_in_galaxy and a.newly_discovered); self.assertFalse(b.first_in_galaxy or b.newly_discovered)
        self.assertTrue(c.newly_discovered); self.assertFalse(c.first_in_galaxy)
    def test_scope_and_planet(self):
        a=self.x.record_scan('A','p1',0); b=self.x.record_scan('A','p1',0,0)
        self.assertNotEqual(a.object_id,b.object_id); self.assertEqual(len(self.x.known('A','p1')),2); self.assertFalse(self.x.known('A','p2'))
        self.x.register_world('B','seed',300); self.assertTrue(self.x.record_scan('B','p2',0).first_in_galaxy)
    def test_config_immutable(self):
        self.x.register_world('A','seed',300)
        with self.assertRaises(ValueError): self.x.register_world('A','another',300)
    def test_bounds(self):
        for args in (('A','p',300),('X','p',0),('A','p',True),('A','p',0,100)):
            with self.assertRaises(ValueError): self.x.record_scan(*args)
    def test_first_concurrent(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex: results=list(ex.map(lambda i:self.x.record_scan('A',f'p{i}',1),range(30)))
        self.assertEqual(sum(r.first_in_galaxy for r in results),1); self.assertTrue(all(r.newly_discovered for r in results))
