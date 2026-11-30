import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.economy import Economy
from pulsarark_lab.research import Research, Technology

class ResearchTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.e=Economy(Path(tmp.name)/'db'); self.e.seed_account('a','data',100)
        self.now=1000
        self.techs=(Technology('sensors-v1',500,(('data',10),)),Technology('navigation-v1',1000,(('data',20),),('sensors-v1',)),Technology('refinery-v1',500,(('data',5),)))
        self.r=Research(self.e,self.techs,clock=lambda:self.now)
    def test_graph(self):
        self.assertLess(self.r.order.index('sensors-v1'),self.r.order.index('navigation-v1'))
    def test_missing_dependency(self):
        with self.assertRaises(ValueError): Research(self.e,[self.techs[1]])
    def test_cycle(self):
        with self.assertRaises(ValueError): Research(self.e,[Technology('a',1,(('data',1),),('b',)),Technology('b',1,(('data',1),),('a',))])
    def test_duplicate_technology(self):
        with self.assertRaises(ValueError): Research(self.e,[self.techs[0]]*2)
    def test_invalid_costs(self):
        for costs in ((('data',True),),(('data',0),),(('data',1),('data',2))):
            with self.subTest(costs=costs),self.assertRaises(ValueError): Technology('x',1,costs)
    def test_prerequisite(self):
        with self.assertRaises(ValueError): self.r.start('j','a','g','navigation-v1')
        self.assertEqual(self.e.balance('a','data'),100)
    def test_progression(self):
        self.assertEqual(self.r.start('j','a','g','sensors-v1'),(1500,'pending')); self.now=1500
        self.assertEqual(self.r.complete('j','a','g'),'completed')
        self.assertEqual(self.r.start('k','a','g','navigation-v1'),(2500,'pending')); self.assertEqual(self.e.balance('a','data'),70)
    def test_start_retry(self):
        self.r.start('j','a','g','sensors-v1'); self.now=1200
        self.assertEqual(self.r.start('j','a','g','sensors-v1'),(1500,'pending')); self.assertEqual(self.e.balance('a','data'),90)
    def test_duplicate_new_id(self):
        self.r.start('j','a','g','sensors-v1')
        with self.assertRaises(ValueError): self.r.start('k','a','g','sensors-v1')
    def test_queue(self):
        self.r.start('j','a','g','sensors-v1')
        with self.assertRaises(ValueError): self.r.start('k','a','g','refinery-v1')
        self.assertEqual(self.e.balance('a','data'),90)
    def test_early(self):
        self.r.start('j','a','g','sensors-v1')
        with self.assertRaises(ValueError): self.r.complete('j','a','g')
    def test_owner_and_world(self):
        self.r.start('j','a','g','sensors-v1'); self.now=1500
        for owner,galaxy in [('b','g'),('a','h')]:
            with self.assertRaises(ValueError): self.r.complete('j',owner,galaxy)
            self.assertEqual(self.r.status(owner,galaxy),())
    def test_world_scoped_unlock(self):
        self.r.start('j','a','g','sensors-v1'); self.now=1500; self.r.complete('j','a','g')
        with self.assertRaises(ValueError): self.r.start('k','a','h','navigation-v1')
    def test_concurrent_start(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: result=list(pool.map(lambda _:self.r.start('j','a','g','sensors-v1'),range(24)))
        self.assertTrue(all(x==(1500,'pending') for x in result)); self.assertEqual(self.e.balance('a','data'),90)
    def test_concurrent_complete(self):
        self.r.start('j','a','g','sensors-v1'); self.now=1500
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool: result=list(pool.map(lambda _:self.r.complete('j','a','g'),range(24)))
        self.assertEqual(result.count('completed'),1); self.assertEqual(result.count('already_completed'),23)
    def test_restart(self):
        self.r.start('j','a','g','sensors-v1'); self.now=1500
        self.assertEqual(Research(self.e,[],clock=lambda:self.now).complete('j','a','g'),'completed')
    def test_id_conflict(self):
        self.r.start('j','a','g','sensors-v1')
        with self.assertRaises(ValueError): self.r.start('j','a','g','refinery-v1')
    def test_insufficient_atomic(self):
        r=Research(self.e,[Technology('x',1,(('data',10),('ore',1)))],clock=lambda:self.now)
        with self.assertRaises(ValueError): r.start('j','a','g','x')
        self.assertEqual(self.e.balance('a','data'),100)
    def test_invalid_clock(self):
        self.now=-1
        with self.assertRaises(ValueError): self.r.start('j','a','g','sensors-v1')
        self.assertEqual(self.e.balance('a','data'),100)
