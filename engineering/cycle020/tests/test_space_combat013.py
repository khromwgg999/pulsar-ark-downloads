"""Transactional space PvE and compatibility tests."""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from pulsarark_lab.economy import Economy, MAX_AMOUNT
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.fleet import FleetTravel
from pulsarark_lab.fleet_fitting import FleetFitting
from pulsarark_lab.navigation import Lane
from pulsarark_lab.universe import generate_system
from pulsarark_lab.space_combat import SpaceCombat, ENEMIES

FIT=('core-I','drive-I','radiator-I','pulse','shield')
FIT2=('core-I','drive-I','radiator-I','pulse','cargo')

class SpaceCombatTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'space.db';self.e=Economy(self.path)
        self.x=Exploration(self.e);self.x.register_world('g','combat-fixture',300)
        self.f=Frontier(self.e);self.f.bootstrap('g',4,range(100));self.f.register_human('g','p');self.f.register_human('g','q')
        # A known signal system in a protected starter region. This is a trusted
        # fixture, not a bypass exposed to game clients.
        self.index=next(i for i in range(100) if generate_system('combat-fixture',i).anomaly=='signal')
        self.system=generate_system('combat-fixture',self.index).id
        self.other_index=next(i for i in range(100) if i!=self.index and generate_system('combat-fixture',i).anomaly=='signal')
        self.other=generate_system('combat-fixture',self.other_index).id
        with self.e.transaction() as db:
            self.body=db.execute('SELECT body FROM frontier_sites WHERE galaxy=? AND system_index=? ORDER BY body LIMIT 1',('g',self.index)).fetchone()[0]
            db.execute("UPDATE frontier_sites SET owner='p',revision=1 WHERE galaxy='g' AND body=?",(self.body,))
            db.execute("INSERT INTO frontier_infrastructure VALUES('g',?,2)",(self.body,))
            db.execute("INSERT INTO frontier_stations VALUES('g',?,'yard','shipyard',0,'active',NULL,0)",(self.body,))
        self.x.record_scan('g','p',self.index)
        self.e.seed_account('p','ore',1000);self.e.seed_account('p','credits',1000);self.e.seed_account('p','fuel',100)
        self.now=1000
        self.travel=FleetTravel(self.e,{'g':(Lane(self.system,self.other,1000),Lane(self.other,self.system,1000))},clock=lambda:self.now)
        self.travel.register_fleet('fleet','p','g',self.system);self.travel.register_fleet('other-fleet','p','g',self.system)
        self.travel.register_fleet('foreign','q','g',self.system)
        self.fit=FleetFitting(self.e);self.fit.refit('g','p','fleet',self.body,'fit',0,'ark-scout',FIT)
        self.c=SpaceCombat(self.e)
    def begin(self):return self.c.begin('g','p','fleet',self.index)
    def act(self,s,stance='attack',request=None):return self.c.act('g','p',s['id'],request or 'step-'+str(s['revision']),s['revision'],stance)
    def finish(self):
        s=self.begin()
        for _ in range(40):
            if s['state']!='active':break
            s=self.act(s)
        return s
    def repair(self,request='repair'):
        v=self.fit.view('g','p','fleet')['condition']
        return self.c.repair('g','p','fleet',self.body,request,v['revision'])
    def test_combat_and_reward(self):
        before=self.e.balance('p','credits');s=self.begin();self.assertEqual(s['enemy_hp'],48)
        s=self.act(s);self.assertEqual(s['enemy_hp'],32);self.assertEqual(s['hull_hp'],91)
        self.assertEqual(self.e.balance('p','credits'),before)
        s=self.act(s);last=s;s=self.act(s);self.assertEqual(s['state'],'won');self.assertEqual(s['hull_hp'],82)
        self.assertEqual(self.e.balance('p','credits'),before+40)
        self.assertEqual(self.act(last),s);self.assertEqual(self.begin(),s);self.assertEqual(self.e.balance('p','credits'),before+40)
    def test_power_guard_and_shield(self):
        s=self.act(self.begin(),'guard');self.assertEqual(s['enemy_hp'],48);self.assertEqual(s['hull_hp'],99);self.assertEqual(s['shield'],0)
        s=self.act(s,'attack');self.assertEqual(s['hull_hp'],90);self.assertEqual(s['enemy_hp'],32)
    def test_persistence_restart(self):
        s=self.act(self.begin());self.c=SpaceCombat(Economy(self.path));self.assertEqual(self.c.view('g','p',s['id']),s)
        out=self.act(s);self.assertEqual(out['revision'],2);self.assertEqual(out['hull_hp'],82)
    def test_stale_and_conflicting_commands(self):
        s=self.begin();out=self.act(s,request='same')
        self.assertEqual(self.act(s,request='same'),out)
        with self.assertRaisesRegex(ValueError,'conflict'):self.act(s,'guard','same')
        with self.assertRaisesRegex(ValueError,'stale'):self.act(s,request='different')
        self.assertEqual(self.c.view('g','p',s['id']),out)
    def test_scope_and_discovery(self):
        with self.assertRaisesRegex(ValueError,'scope'):self.c.begin('g','p','foreign',self.index)
        with self.assertRaisesRegex(ValueError,'discovered'):self.c.begin('g','p','fleet',self.other_index)
        s=self.begin()
        with self.assertRaisesRegex(ValueError,'scope'):self.c.view('g','q',s['id'])
        with self.assertRaisesRegex(ValueError,'scope'):self.c.act('g','q',s['id'],'steal',0,'attack')
    def test_no_reroll(self):
        s=self.begin();out=self.act(s,'withdraw');self.assertEqual(out['state'],'withdrawn')
        with self.assertRaisesRegex(ValueError,'assigned'):self.c.begin('g','p','other-fleet',self.index)
        self.assertEqual(self.begin(),out);self.assertEqual(self.e.balance('p','credits'),1000)
    def test_battle_locks_travel_refit_repair(self):
        self.begin()
        with self.assertRaisesRegex(ValueError,'engaged'):self.travel.launch('jump','fleet','p','g',self.other,allowed={self.system,self.other})
        with self.assertRaisesRegex(ValueError,'engaged'):self.fit.refit('g','p','fleet',self.body,'newfit',1,'ark-scout',FIT2)
        with self.assertRaisesRegex(ValueError,'engaged'):self.repair()
        self.assertEqual(self.e.balance('p','fuel'),100)
    def test_repair_cost_idempotency_history_and_refit(self):
        s=self.finish();before=self.e.balance('p','credits');rev=self.fit.view('g','p','fleet')['condition']['revision']
        with self.assertRaisesRegex(ValueError,'repair'):self.fit.refit('g','p','fleet',self.body,'newfit',1,'ark-scout',FIT2)
        r=self.repair();self.assertEqual(r['cost'],36);self.assertEqual(r['hp'],100)
        self.assertEqual(self.e.balance('p','credits'),before-36)
        self.assertEqual(self.c.repair('g','p','fleet',self.body,'repair',rev),r)
        with self.assertRaisesRegex(ValueError,'stale'):self.c.repair('g','p','fleet',self.body,'another',rev)
        self.fit.refit('g','p','fleet',self.body,'newfit',1,'ark-scout',FIT2)
        self.assertEqual(self.c.view('g','p',s['id']),s)
    def test_repair_no_funds_rollback(self):
        self.finish();before=self.fit.view('g','p','fleet')['condition']
        self.e.transfer('drain','p','sink','credits',self.e.balance('p','credits'))
        with self.assertRaisesRegex(ValueError,'insufficient'):self.repair()
        self.assertEqual(self.fit.view('g','p','fleet')['condition'],before)
    def test_defeat_preserves_fleet_and_allows_travel(self):
        s=self.begin();before=self.e.balance('p','credits')
        while s['state']=='active':s=self.act(s,'guard')
        self.assertEqual(s['state'],'defeated') # sustained shielding overheats this loadout
        self.assertEqual(s['hull_hp'],1);self.assertEqual(s['reward'],0)
        self.assertEqual(self.e.balance('p','credits'),before)
        self.travel.launch('jump','fleet','p','g',self.other,allowed={self.system,self.other})
        self.now+=1000;self.travel.arrive('jump','p','g');self.assertEqual(self.travel.location('fleet','p','g'),self.other)
        with self.assertRaisesRegex(ValueError,'system'):self.repair()
    def test_concurrent_commands(self):
        s=self.begin()
        def submit(i):
            try:return self.act(s,request='r'+str(i))
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=8) as ex:results=list(ex.map(submit,range(12)))
        accepted=[r for r in results if r];self.assertEqual(len(accepted),1);self.assertEqual(accepted[0]['hull_hp'],91)
    def test_concurrent_reward_once(self):
        s=self.act(self.act(self.begin()));before=self.e.balance('p','credits')
        with ThreadPoolExecutor(max_workers=8) as ex:results=list(ex.map(lambda _:self.act(s,request='win'),range(12)))
        self.assertTrue(all(x==results[0] for x in results));self.assertEqual(self.e.balance('p','credits'),before+40)
    def test_capped_reward(self):
        with self.e.transaction() as db:db.execute("UPDATE balances SET amount=? WHERE owner='p' AND resource='credits'",(MAX_AMOUNT-5,))
        s=self.finish();self.assertEqual(s['reward'],5);self.assertEqual(self.e.balance('p','credits'),MAX_AMOUNT)
    def test_legacy_fitted_fleet(self):
        with self.e.transaction() as db:db.execute("DELETE FROM fleet_condition WHERE fleet='fleet'")
        self.assertEqual(self.fit.view('g','p','fleet')['condition']['hp'],100)
        self.assertEqual(self.begin()['hull_hp'],100)
    def test_travelling_fleet_cannot_start(self):
        self.travel.launch('jump','fleet','p','g',self.other,allowed={self.system,self.other})
        with self.assertRaisesRegex(ValueError,'travelling'):self.begin()
    def test_no_combat_module(self):
        self.fit.refit('g','p','fleet',self.body,'unarmed',1,'ark-scout',('core-I','drive-I','radiator-I','scanner','cargo'))
        with self.assertRaisesRegex(ValueError,'combat module'):self.begin()
    def test_overheat_and_vent(self):
        s=self.begin()
        # Trusted fixture simulates an overheated prior tick.
        with self.e.transaction() as db:db.execute("UPDATE fleet_condition SET temperature=80 WHERE fleet='fleet'")
        a=self.act(s);self.assertEqual(a['enemy_hp'],48);self.assertLess(a['temperature'],80)
        b=self.act(a,'vent');self.assertEqual(b['enemy_hp'],48);self.assertLess(b['temperature'],a['temperature'])
        c=self.act(b);self.assertEqual(c['enemy_hp'],32)
    def test_no_powered_combat_module(self):
        self.fit.refit('g','p','fleet',self.body,'power-starved',1,'ark-scout',('core-I','drive-II','radiator-I','disruptor',None))
        with self.assertRaisesRegex(ValueError,'powered combat module'):self.begin()
    def test_bad_revision_or_stance(self):
        s=self.begin()
        for rev,stance in ((True,'attack'),(-1,'guard'),(0,'invented')):
            with self.assertRaises(ValueError):self.c.act('g','p',s['id'],'bad',rev,stance)
        self.assertEqual(self.c.view('g','p',s['id']),s)

if __name__=='__main__':unittest.main()
