import concurrent.futures
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.galaxy import GalaxyRegistry, Rejected, CAPACITY
from pulsarark_lab.coordinates import Axis, Position, SECTOR_MM

class GalaxyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'lab.db'
        self.reg=GalaxyRegistry(self.path)
        self.reg.add_galaxy('a','v1'); self.reg.add_galaxy('b','v1')
    def fill(self,g,n,occupied=False):
        for i in range(n):
            p=f'{g}-{i}'; self.reg.reserve(g,p)
            if occupied: self.reg.occupy(g,p)
    def test_capacity_boundary(self):
        self.fill('a',100)
        with self.assertRaisesRegex(Rejected,'capacity'): self.reg.reserve('a','extra')
        self.assertEqual(self.reg.counts('a'),(100,0))
    def test_reserved_and_occupied_share_capacity(self):
        self.fill('a',99,True); self.reg.reserve('a','reserved')
        self.assertEqual(self.reg.counts('a'),(1,99))
        with self.assertRaises(Rejected): self.reg.reserve('a','extra')
    def test_retry_reserve(self):
        self.assertEqual(self.reg.reserve('a','p'),'reserved')
        self.assertEqual(self.reg.reserve('a','p'),'reserved')
        self.assertEqual(self.reg.counts('a'),(1,0))
    def test_retry_occupied_no_downgrade(self):
        self.reg.reserve('a','p'); self.reg.occupy('a','p')
        self.assertEqual(self.reg.occupy('a','p'),'occupied')
        self.assertEqual(self.reg.reserve('a','p'),'occupied')
        self.assertEqual(self.reg.counts('a'),(0,1))
    def test_occupy_requires_reservation(self):
        with self.assertRaises(Rejected): self.reg.occupy('a','p')
    def test_cancel_only_reserved(self):
        self.reg.reserve('a','p'); self.reg.occupy('a','p'); self.reg.reserve('a','q')
        self.assertFalse(self.reg.cancel_reservation('a','p'))
        self.assertTrue(self.reg.cancel_reservation('a','q'))
        self.assertFalse(self.reg.cancel_reservation('a','q'))
        self.assertEqual(self.reg.counts('a'),(0,1))
    def test_concurrent_unique_requests(self):
        def attempt(i):
            try: self.reg.reserve('a',f'p{i}'); return True
            except Rejected as e:
                self.assertEqual(str(e),'capacity exceeded'); return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            self.assertEqual(sum(pool.map(attempt,range(120))),100)
        self.assertEqual(self.reg.counts('a'),(100,0))
    def test_concurrent_retries(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(list(pool.map(lambda _:self.reg.reserve('a','p'),range(20))),['reserved']*20)
        self.assertEqual(self.reg.counts('a'),(1,0))
    def test_direct_sql_capacity(self):
        self.fill('a',100)
        with closing(sqlite3.connect(self.path)) as db, db:
            with self.assertRaisesRegex(sqlite3.IntegrityError,'capacity'): db.execute("INSERT INTO seats VALUES ('a','extra','reserved')")
    def test_direct_sql_move_capacity(self):
        self.fill('a',100); self.reg.reserve('b','p')
        with closing(sqlite3.connect(self.path)) as db, db:
            with self.assertRaisesRegex(sqlite3.IntegrityError,'capacity'): db.execute("UPDATE seats SET galaxy='a' WHERE galaxy='b' AND player='p'")
        self.assertEqual(self.reg.counts('b'),(1,0))
    def test_frozen_galaxy(self):
        self.reg.add_galaxy('c','v1','frozen')
        with self.assertRaises(Rejected): self.reg.reserve('c','p')
    def test_unknown_galaxy(self):
        with self.assertRaises(Rejected): self.reg.reserve('missing','p')
    def test_invalid_id(self):
        with self.assertRaises(Rejected): self.reg.reserve('a','   ')
    def test_preflight_95_no_write(self):
        self.fill('a',42,True); self.fill('b',53)
        report=self.reg.preflight('a','b')
        self.assertTrue(report.passes_capacity_preflight)
        self.assertEqual((report.combined,report.remaining),(95,5))
        self.assertEqual(self.reg.counts('a'),(0,42)); self.assertEqual(self.reg.counts('b'),(53,0))
        self.assertTrue(report.pending)
    def test_preflight_exact_100(self):
        self.fill('a',42); self.fill('b',58)
        self.assertTrue(self.reg.preflight('a','b').passes_capacity_preflight)
        self.assertEqual(self.reg.preflight('a','b').remaining,0)
    def test_preflight_101(self):
        self.fill('a',42); self.fill('b',59)
        self.assertIn('capacity exceeded',self.reg.preflight('a','b').blockers)
    def test_preflight_incompatible_rules(self):
        self.reg.add_galaxy('c','v2')
        self.assertIn('ruleset mismatch',self.reg.preflight('a','c').blockers)
    def test_preflight_duplicate_identity(self):
        self.reg.reserve('a','p'); self.reg.reserve('b','p')
        self.assertIn('duplicate player membership requires policy',self.reg.preflight('a','b').blockers)
    def test_preflight_frozen(self):
        self.reg.add_galaxy('c','v1','frozen')
        self.assertIn('galaxy not open',self.reg.preflight('a','c').blockers)
    def test_preflight_self(self):
        with self.assertRaises(Rejected): self.reg.preflight('a','a')
    def test_reopen_persistence(self):
        self.reg.reserve('a','p'); self.reg.occupy('a','p')
        self.assertEqual(GalaxyRegistry(self.path).counts('a'),(0,1))

class CoordinateTests(unittest.TestCase):
    def test_positive_boundary(self): self.assertEqual(Axis(4,SECTOR_MM),Axis(5,0))
    def test_negative_boundary(self): self.assertEqual(Axis(0,-1),Axis(-1,SECTOR_MM-1))
    def test_multiple_sectors(self): self.assertEqual(Axis(4,0).move(-2*SECTOR_MM-1),Axis(1,SECTOR_MM-1))
    def test_large_coordinate_precision(self):
        a=Axis(10**18,23); b=Axis(10**18,20)
        self.assertEqual(a.relative_mm(b),3)
    def test_relative_cross_boundary(self): self.assertEqual(Axis(5,1).relative_mm(Axis(4,SECTOR_MM-1)),2)
    def test_camera_relative_position(self):
        o=Position(Axis(10**18,10),Axis(-10**18,1),Axis(0,0))
        p=Position(o.x.move(3),o.y.move(-2000),o.z.move(1000))
        self.assertEqual(p.local_metres(o),(0.003,-2.0,1.0))
    def test_remote_rejected(self):
        o=Position(Axis(0,0),Axis(0,0),Axis(0,0))
        with self.assertRaises(ValueError): Position(Axis(1,0),o.y,o.z).local_metres(o)
    def test_exact_radius(self):
        o=Position(Axis(0,0),Axis(0,0),Axis(0,0))
        self.assertEqual(Position(Axis(0,20_000_000),o.y,o.z).local_metres(o),(20000.0,0.0,0.0))
    def test_reject_float(self):
        with self.assertRaises(TypeError): Axis(0,0.5)

if __name__=='__main__': unittest.main()
