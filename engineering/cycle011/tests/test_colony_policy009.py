import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from pulsarark_lab.android_policy import (COLONY_LIMITS, EXPANSION_INTERVAL,
    MAX_NEW_COLONIES_PER_TICK, world_colony_limit, infrastructure_cost, can_expand)
from pulsarark_lab.economy import Economy
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.battle_state import decode, encode


class ColonyBalanceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.e=Economy(Path(tmp.name)/'db');self.x=Exploration(self.e)
        self.x.register_world('g','demo-seed',300)
        self.f=Frontier(self.e);self.f.bootstrap('g',12,range(100));self.f.register_human('g','p')
        self.e.seed_account('p','credits',1000)

    def tick(self,n=1):
        for _ in range(n): self.f.advance_world('g',self.f.overview('g','p')['turn'])

    def owners(self):
        with self.e.transaction() as db:
            return dict(db.execute("SELECT s.body,s.owner FROM frontier_sites s JOIN frontier_actors a ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE s.galaxy='g' AND a.kind='android'"))

    def accelerate(self,turn=11):
        # Trusted fixture puts all actors in an eligible expansion state;
        # production code still must enforce the galaxy/per-tick budgets.
        with self.e.transaction() as db:
            db.execute("UPDATE frontier_worlds SET turn=? WHERE galaxy='g'",(turn,))
            db.execute("UPDATE frontier_actors SET ore=10000,tech=20 WHERE galaxy='g' AND kind='android'")
            db.execute("INSERT INTO frontier_infrastructure SELECT galaxy,body,3 FROM frontier_sites WHERE galaxy='g' AND owner IS NOT NULL ON CONFLICT(galaxy,body) DO UPDATE SET level=3")

    def free_site(self,protected=1):
        with self.e.transaction() as db:
            return db.execute("SELECT body,system_index,planet_index,resource FROM frontier_sites WHERE galaxy='g' AND owner IS NULL AND protected=? ORDER BY body LIMIT 1",(protected,)).fetchone()

    def found(self):
        s=self.free_site();self.x.record_scan('g','p',s[1],s[2]);o=self.f.offer('g','p')
        self.assertEqual(self.f.choose('g','p',o['id'],'colonize')['body'],s[0]);return s

    def test_policy_boundaries(self):
        self.assertEqual(world_colony_limit(12),24)
        self.assertEqual(world_colony_limit(50),100)
        self.assertFalse(can_expand('merchant',1,11,0))
        self.assertTrue(can_expand('merchant',1,12,0))
        self.assertFalse(can_expand('merchant',2,100,0))
        self.assertTrue(can_expand('expansionist',2,100,0))
        self.assertFalse(can_expand('expansionist',3,100,0))
        for n in (-1,51,True):
            with self.assertRaises(ValueError):world_colony_limit(n)

    def test_no_early_expansion(self):
        self.accelerate(0);initial=self.owners();self.tick(EXPANSION_INTERVAL-1)
        self.assertEqual(self.owners(),initial)
        self.tick();self.assertEqual(len(self.owners()),13)

    def test_concurrent_tick_and_restart(self):
        self.accelerate()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            result=list(ex.map(lambda _:self.f.advance_world('g',11),range(16)))
        self.assertEqual(result,[12]*16);self.assertEqual(len(self.owners()),13)
        self.f=Frontier(self.e);self.assertEqual(self.f.advance_world('g',11),12)
        self.assertEqual(len(self.owners()),13)

    def test_long_run_and_history(self):
        self.tick(300)
        with self.e.transaction() as db:
            rows=db.execute("SELECT a.style,count(s.body),a.tech,a.fleet FROM frontier_actors a LEFT JOIN frontier_sites s ON a.galaxy=s.galaxy AND a.actor=s.owner WHERE a.galaxy='g' AND a.kind='android' GROUP BY a.actor").fetchall()
            self.assertEqual(sum(r[1] for r in rows),24)
            self.assertTrue(all(1<=n<=COLONY_LIMITS[style] and tech>0 and fleet>0 for style,n,tech,fleet in rows))
            self.assertEqual(db.execute("SELECT count(*) FROM frontier_sites WHERE galaxy='g' AND protected=1 AND owner IS NOT NULL").fetchone()[0],0)
            self.assertGreater(db.execute("SELECT count(*) FROM frontier_infrastructure WHERE galaxy='g'").fetchone()[0],0)
            history=db.execute("SELECT actor,turn FROM frontier_history WHERE galaxy='g' AND kind='expanded' ORDER BY turn").fetchall()
            last={};ticks={}
            for actor,t in history:
                self.assertGreaterEqual(t-last.get(actor,0),EXPANSION_INTERVAL);last[actor]=t
                ticks[t]=ticks.get(t,0)+1
            self.assertTrue(all(n<=MAX_NEW_COLONIES_PER_TICK for n in ticks.values()))
            self.assertEqual(len(history),12)

    def test_legacy_over_cap_preserved(self):
        with self.e.transaction() as db:
            actors=[r[0] for r in db.execute("SELECT actor FROM frontier_actors WHERE galaxy='g' AND kind='android' ORDER BY actor")]
            bodies=[r[0] for r in db.execute("SELECT body FROM frontier_sites WHERE galaxy='g' AND protected=0 AND owner IS NULL ORDER BY body LIMIT 36")]
            for i,body in enumerate(bodies):db.execute("UPDATE frontier_sites SET owner=?,revision=1 WHERE galaxy='g' AND body=?",(actors[i%12],body))
        self.accelerate();before=self.owners();self.assertEqual(len(before),48)
        self.tick(30);self.assertEqual(self.owners(),before)
        self.assertFalse(self.f.bootstrap('g',12,range(100)))

    def test_open_offer_reservation(self):
        self.accelerate();s=self.free_site(0)
        with self.e.transaction() as db:
            db.execute("UPDATE frontier_sites SET protected=1 WHERE galaxy='g' AND owner IS NULL AND body<>?",(s[0],))
        self.x.record_scan('g','p',s[1],s[2]);o=self.f.offer('g','p');self.assertEqual(o['body'],s[0])
        self.tick(4);self.assertNotIn(s[0],self.owners())
        self.tick();self.assertIn(s[0],self.owners())

    def test_human_upgrade_concurrent_and_income(self):
        s=self.found();self.e.seed_account('p','ore',500)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            result=list(ex.map(lambda _:self.f.upgrade_colony('g','p',s[0],'upgrade1'),range(16)))
        self.assertEqual(result,[1]*16);self.assertEqual(self.e.balance('p','ore'),430)
        self.assertEqual(self.f.upgrade_colony('g','p',s[0],'upgrade2'),2)
        self.assertEqual(self.f.upgrade_colony('g','p',s[0],'upgrade1'),1)
        self.assertEqual(self.f.upgrade_colony('g','p',s[0],'upgrade3'),3)
        self.assertEqual(self.e.balance('p','ore'),140)
        with self.assertRaises(ValueError):self.f.upgrade_colony('g','p',s[0],'upgrade4')
        self.f=Frontier(self.e);self.tick()
        self.assertEqual(self.e.balance('p','ore'),140+1+s[3]//25+3)
        self.assertEqual(self.f.overview('g','p')['known_sites'][0]['infrastructure_level'],3)
        self.assertEqual(sum(h['kind']=='developed' for h in self.f.overview('g','p')['history']),3)

    def test_upgrade_funds_and_ownership(self):
        s=self.found()
        with self.assertRaisesRegex(ValueError,'insufficient ore'):self.f.upgrade_colony('g','p',s[0],'u')
        self.assertEqual(self.f.overview('g','p')['known_sites'][0]['infrastructure_level'],0)
        self.e.seed_account('p','ore',100)
        enemy=next(iter(self.owners()))
        with self.assertRaisesRegex(ValueError,'not owned'):self.f.upgrade_colony('g','p',enemy,'u')
        self.assertEqual(self.e.balance('p','ore'),100)
        self.assertEqual(self.f.upgrade_colony('g','p',s[0],'u'),1)
        with self.assertRaisesRegex(ValueError,'conflict'):self.f.upgrade_colony('g','p',enemy,'u')

    def test_upgrade_survives_conquest(self):
        with self.e.transaction() as db:
            body,i,j,resource=db.execute("SELECT body,system_index,planet_index,resource FROM frontier_sites WHERE galaxy='g' AND owner IS NOT NULL ORDER BY body LIMIT 1").fetchone()
            db.execute("INSERT INTO frontier_infrastructure VALUES('g',?,2)",(body,))
        self.x.record_scan('g','p',i,j);offer=self.f.offer('g','p');battle=self.f.choose('g','p',offer['id'],'operation')['battle']
        # Trusted fixture puts the validated battle checkpoint one tick before
        # capture. Full command-driven victory is covered by cycle 008 tests.
        with self.e.transaction() as db:
            op=decode(db.execute('SELECT snapshot FROM frontier_battles WHERE id=?',(battle,)).fetchone()[0]);op._add('human','scout',op.objective);op.capture['human']=14
            db.execute('UPDATE frontier_battles SET snapshot=? WHERE id=?',(encode(op),battle))
        self.assertEqual(self.f.advance_battle(battle,0),'won');s=self.f.overview('g','p')['known_sites'][0]
        self.assertEqual((s['owner'],s['infrastructure_level']),('p',2))
        self.tick();self.assertEqual(self.e.balance('p','ore'),1+resource//25+2)

    def test_additive_schema_for_old_world(self):
        # Simulated old lab database, no original/production data touched.
        with self.e.transaction() as db:
            db.execute('DROP TABLE frontier_infrastructure');db.execute('DROP TABLE frontier_upgrades')
        before=self.owners();self.f=Frontier(self.e)
        self.assertEqual(before,self.owners());self.assertFalse(self.f.bootstrap('g',12,range(100)))
        self.tick();self.assertEqual(before,self.owners())


if __name__=='__main__':unittest.main()
