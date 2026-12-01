import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.galaxy import GalaxyRegistry, Rejected
from pulsarark_lab.merge_plan import MergePlanner

class MergePlanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.r = GalaxyRegistry(Path(temp.name)/'registry.db')
        self.r.add_galaxy('A','v1'); self.r.add_galaxy('B','v1')
        self.p = MergePlanner(self.r)
    def test_stable_and_read_only(self):
        self.r.reserve('A','a'); self.r.reserve('B','b')
        before = self.p.plan('A','B')
        self.assertEqual(before, self.p.plan('A','B'))
        self.assertTrue(self.p.revalidate(before))
        self.assertEqual(self.r.counts('A'),(1,0)); self.assertEqual(self.r.counts('B'),(1,0))
        self.assertEqual(before.remaining,98)
    def test_membership_swap_stale_even_same_count(self):
        self.r.reserve('A','a'); before = self.p.plan('A','B')
        self.r.cancel_reservation('A','a'); self.r.reserve('A','b')
        self.assertEqual(self.p.plan('A','B').source_count,before.source_count)
        self.assertFalse(self.p.revalidate(before))
    def test_occupation_stale(self):
        self.r.reserve('A','a'); before = self.p.plan('A','B'); self.r.occupy('A','a')
        self.assertFalse(self.p.revalidate(before))
    def test_capacity(self):
        for i in range(51): self.r.reserve('A',f'a{i}'); self.r.reserve('B',f'b{i}')
        result = self.p.plan('A','B')
        self.assertEqual(result.remaining,-2)
        self.assertIn('capacity exceeded',result.blockers)
        self.assertFalse(self.p.revalidate(result))
    def test_duplicate_identity(self):
        self.r.reserve('A','a'); self.r.reserve('B','a')
        self.assertFalse(self.p.plan('A','B').passes_preflight)
    def test_ruleset_mismatch(self):
        self.r.add_galaxy('C','v2')
        self.assertIn('ruleset mismatch',self.p.plan('A','C').blockers)
    def test_frozen(self):
        self.r.add_galaxy('C','v1','frozen')
        self.assertIn('galaxy not open',self.p.plan('A','C').blockers)
    def test_same_galaxy(self):
        with self.assertRaises(Rejected): self.p.plan('A','A')
