"""Versioned fleet combat: independent ship state and identical manual/auto rules."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from pulsarark_lab.economy import Economy, MAX_AMOUNT
from pulsarark_lab.exploration import Exploration
from pulsarark_lab.fleet import FleetTravel
from pulsarark_lab.fleet_fitting import FleetFitting
from pulsarark_lab.fleet_roster import FleetRoster
from pulsarark_lab import fleet_roster_state as roster
from pulsarark_lab.frontier import Frontier
from pulsarark_lab.navigation import Lane
from pulsarark_lab.space_combat import SpaceCombat, TURN_LIMIT
from pulsarark_lab.universe import generate_system

FIT=('core-I','drive-I','radiator-I','pulse','shield')
CARGO=('core-I','drive-I','radiator-I','cargo','cargo')


class SquadronCombatTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'squadron.db';self.e=Economy(self.path)
        self.g='g';self.p='p';self.fleet='fleet';self.seed='combat-fixture'
        self.x=Exploration(self.e);self.x.register_world(self.g,self.seed,300)
        frontier=Frontier(self.e);frontier.bootstrap(self.g,4,range(100));frontier.register_human(self.g,self.p)
        self.index=next(i for i in range(100) if generate_system(self.seed,i).anomaly=='signal')
        self.system=generate_system(self.seed,self.index).id
        self.other=generate_system(self.seed,(self.index+1)%300).id
        self.x.record_scan(self.g,self.p,self.index)
        with self.e.transaction() as db:
            self.body=db.execute('SELECT body FROM frontier_sites WHERE galaxy=? AND system_index=? ORDER BY body LIMIT 1',
                                 (self.g,self.index)).fetchone()[0]
            db.execute('UPDATE frontier_sites SET owner=?,revision=1 WHERE galaxy=? AND body=?',(self.p,self.g,self.body))
            db.execute('INSERT INTO frontier_infrastructure VALUES(?,?,2)',(self.g,self.body))
            db.execute("INSERT INTO frontier_stations VALUES(?,?,'yard','shipyard',0,'active',NULL,0)",(self.g,self.body))
        for resource,amount in (('ore',10000),('credits',1000),('fuel',100)):
            self.e.seed_account(self.p,resource,amount)
        self.travel=FleetTravel(self.e,{self.g:(Lane(self.system,self.other,1000),Lane(self.other,self.system,1000))},clock=lambda:1000)
        self.travel.register_fleet(self.fleet,self.p,self.g,self.system)
        self.fit=FleetFitting(self.e)
        self.fit.refit(self.g,self.p,self.fleet,self.body,'initial-fit',0,'ark-scout',FIT)
        self.roster=FleetRoster(self.e);self.c=SpaceCombat(self.e)
        self.flagship=roster.flagship_id(self.fleet)
        self.escort=self.roster.commission(self.g,self.p,self.fleet,self.body,'escort',0,'ark-scout',FIT)['ship']['id']

    def begin(self):
        return self.c.begin(self.g,self.p,self.fleet,self.index)

    def act(self,report,stance='attack',orders=None,request=None):
        return self.c.act(self.g,self.p,report['id'],request or 'manual-'+str(report['revision']),report['revision'],stance,orders)

    def auto(self,report,steps=1,policy='balanced',request=None):
        return self.c.auto(self.g,self.p,report['id'],request or 'auto-'+str(report['revision']),report['revision'],steps,policy)

    def members(self):
        with self.e.transaction() as db:return roster.members(db,self.fleet)

    def trusted_condition(self,ship_id,hp=None,temperature=None):
        with self.e.transaction() as db:
            s=next(s for s in roster.members(db,self.fleet) if s.id==ship_id)
            roster.save_condition(db,self.fleet,s,s.hp if hp is None else hp,s.temperature if temperature is None else temperature)

    @staticmethod
    def by_id(report):return {s['id']:s for s in report['ships']}

    def test_combined_volley_individual_damage_and_one_reward(self):
        s=self.begin();self.assertEqual(s['rules_version'],2)
        self.assertEqual((s['fleet_hull_hp'],s['fleet_hull_max_hp'],s['active_ships']),(200,200,2))
        a=self.act(s)
        self.assertEqual(a['enemy_hp'],16);self.assertEqual(a['fleet_hull_hp'],191)
        self.assertEqual(a['target'],min(self.flagship,self.escort))
        b=self.act(a);self.assertEqual(b['state'],'won');self.assertIsNone(b['target'])
        self.assertEqual(b['fleet_hull_hp'],191);self.assertEqual(b['reward'],40)
        self.assertEqual(self.e.balance(self.p,'credits'),1040)
        self.assertEqual(self.act(a),b);self.assertEqual(self.begin(),b)
        with self.assertRaises(ValueError):self.act(b)
        self.assertEqual(self.e.balance(self.p,'credits'),1040)

    def test_screening_individual_heat_and_flagship_fields(self):
        a=self.act(self.begin(),orders={self.flagship:'guard'})
        ships=self.by_id(a)
        self.assertEqual(a['target'],self.flagship);self.assertEqual(a['enemy_hp'],32)
        self.assertEqual((ships[self.flagship]['hp'],ships[self.escort]['hp']),(99,100))
        self.assertEqual((ships[self.flagship]['temperature'],ships[self.escort]['temperature']),(5,2))
        self.assertEqual((a['hull_hp'],a['temperature']),(99,5))
        self.assertEqual(a['fleet_hull_hp'],199)

    def test_guard_selection_healthiest_then_stable_id(self):
        self.trusted_condition(self.flagship,hp=60)
        a=self.act(self.begin(),'guard')
        self.assertEqual(a['target'],self.escort)
        self.assertEqual(self.by_id(a)[self.flagship]['hp'],60)
        self.assertEqual(self.by_id(a)[self.escort]['hp'],99)

    def test_overheating_is_local_to_ship(self):
        self.trusted_condition(self.flagship,temperature=80)
        a=self.act(self.begin())
        ships=self.by_id(a)
        self.assertEqual(a['enemy_hp'],32)
        self.assertEqual(ships[self.flagship]['damage'],0)
        self.assertEqual(ships[self.escort]['damage'],16)
        self.assertLess(ships[self.flagship]['temperature'],80)
        self.assertEqual(ships[self.escort]['temperature'],2)

    def test_auto_screening_is_useful_and_manual_replays_identically(self):
        s=self.begin();other=self.path.with_name('manual.db')
        source=sqlite3.connect(self.path);dest=sqlite3.connect(other)
        try:source.backup(dest)
        finally:source.close();dest.close()
        auto=self.auto(s,steps=8)
        self.assertEqual(auto['battle']['state'],'won')
        self.assertEqual(len(auto['steps']),2)
        self.assertIn('guard',auto['steps'][0]['orders'].values())
        self.assertEqual(auto['battle']['fleet_hull_hp'],199)
        manual=SpaceCombat(Economy(other));last=None
        for step in auto['steps']:
            last=manual.act(self.g,self.p,s['id'],'replay-'+str(step['revision']),step['revision']-1,step['stance'],step['orders'])
        self.assertEqual(last,auto['battle'])
        self.assertEqual(manual.e.balance(self.p,'credits'),self.e.balance(self.p,'credits'))
        with manual.e.transaction() as db:other_members=roster.members(db,self.fleet)
        self.assertEqual(other_members,self.members())

    def test_mixed_manual_auto_and_restart(self):
        a=self.act(self.begin(),orders={self.flagship:'vent',self.escort:'guard'})
        self.assertEqual(a['enemy_hp'],48)
        b=self.auto(a,request='switch')
        self.c=SpaceCombat(Economy(self.path))
        self.assertEqual(self.auto(a,request='switch'),b)
        c=self.act(b['battle'])
        self.assertEqual(c['state'],'won')
        self.assertEqual(self.e.balance(self.p,'credits'),1040)

    def test_invalid_orders_are_atomic(self):
        s=self.begin();before=self.members()
        invalid=[[],True,{'foreign':'attack'},{self.flagship:'withdraw'},{self.flagship:[]},
                 {1:'attack'},{self.flagship:'invented'}]
        for orders in invalid:
            with self.subTest(orders=orders):
                with self.assertRaises(ValueError):self.act(s,orders=orders)
        with self.assertRaises(ValueError):self.act(s,'withdraw',{self.escort:'guard'})
        self.assertEqual(self.c.view(self.g,self.p,s['id']),s)
        self.assertEqual(self.members(),before)

    def test_order_identity_and_auth_scope(self):
        s=self.begin();out=self.act(s,orders={self.flagship:'guard'},request='same')
        self.assertEqual(self.act(s,orders={self.flagship:'guard'},request='same'),out)
        with self.assertRaisesRegex(ValueError,'conflict'):self.act(s,orders={self.escort:'guard'},request='same')
        with self.assertRaisesRegex(ValueError,'stale'):self.act(s,request='new')
        with self.assertRaisesRegex(ValueError,'scope'):
            self.c.act(self.g,'other',s['id'],'same',0,'attack',{self.flagship:'guard'})
        self.assertEqual(self.c.view(self.g,self.p,s['id']),out)

    def test_disabled_ship_does_not_fire_and_defeat_preserves_hulls(self):
        s=self.begin();self.trusted_condition(self.escort,hp=2)
        a=self.act(s,'vent')
        self.assertEqual(self.by_id(a)[self.escort]['hp'],1);self.assertEqual(a['active_ships'],1)
        disabled_before=next(s for s in self.members() if s.id==self.escort)
        with self.assertRaisesRegex(ValueError,'active ship'):self.act(a,orders={self.escort:'attack'})
        self.trusted_condition(self.flagship,hp=2)
        b=self.act(a,'vent')
        self.assertEqual(b['state'],'defeated');self.assertEqual(b['fleet_hull_hp'],2)
        self.assertEqual(b['reward'],0);self.assertEqual(self.e.balance(self.p,'credits'),1000)
        self.assertEqual(next(s for s in self.members() if s.id==self.escort),disabled_before)
        trip=self.travel.launch('escape',self.fleet,self.p,self.g,self.other,allowed={self.system,self.other})
        self.assertEqual(trip.fuel,2)

    def test_withdraw_is_fleet_wide_with_disabled_towed(self):
        s=self.begin();self.trusted_condition(self.escort,hp=1)
        before=self.members()
        out=self.act(s,'withdraw')
        self.assertEqual(out['state'],'withdrawn');self.assertEqual(out['enemy_hp'],48)
        self.assertEqual(out['fleet_hull_hp'],101)
        self.assertEqual(self.members()[1],before[1])
        self.assertEqual(self.e.balance(self.p,'credits'),1000)

    def test_caution_retreat_and_kill_precedence(self):
        s=self.begin()
        for sid in (self.flagship,self.escort):self.trusted_condition(sid,hp=2)
        other=self.path.with_name('retreat-replay.db')
        source=sqlite3.connect(self.path);dest=sqlite3.connect(other)
        try:source.backup(dest)
        finally:source.close();dest.close()
        out=self.auto(s,policy='cautious')
        self.assertEqual(out['battle']['state'],'withdrawn')
        self.assertEqual(out['steps'][0]['stance'],'withdraw');self.assertIsNone(out['steps'][0]['orders'])
        step=out['steps'][0]
        manual=SpaceCombat(Economy(other))
        self.assertEqual(manual.act(self.g,self.p,s['id'],'retreat',0,step['stance'],step['orders']),out['battle'])
        # A finishing volley wins before risk evaluation, without an enemy hit.
        with self.e.transaction() as db:
            ships=roster.members(db,self.fleet)
        stance,orders,reasons=self.c._select_squadron_orders(ships,{'damage':9},16,{s.id:0 for s in ships},0,'cautious')
        self.assertEqual(stance,'attack');self.assertEqual(set(orders.values()),{'attack'})
        self.assertEqual(set(reasons.values()),{'finishing_volley'})

    def test_withdraw_needs_every_active_drive(self):
        s=self.begin()
        original=self.c._project
        def no_drive(fit,condition,spec,enemy,shield,revision,stance):
            if stance=='withdraw' and condition.hp==60:raise ValueError('drive unavailable')
            return original(fit,condition,spec,enemy,shield,revision,stance)
        self.trusted_condition(self.escort,hp=60)
        before=self.members()
        with patch.object(SpaceCombat,'_project',side_effect=no_drive):
            with self.assertRaisesRegex(ValueError,'drive'):self.act(s,'withdraw')
        self.assertEqual(self.members(),before);self.assertEqual(self.c.view(self.g,self.p,s['id']),s)

    def test_three_different_ships_finish_one_combined_volley(self):
        industrial=('core-II','drive-I','radiator-II','disruptor','shield',None)
        third=self.roster.commission(self.g,self.p,self.fleet,self.body,'industrial',1,'ark-industrial',industrial)['ship']['id']
        out=self.auto(self.begin(),8)
        ships=self.by_id(out['battle'])
        self.assertEqual(out['battle']['state'],'won');self.assertEqual(len(out['steps']),1)
        self.assertEqual(out['battle']['active_ships'],3);self.assertEqual(out['battle']['fleet_hull_hp'],360)
        self.assertEqual(ships[third]['damage'],25);self.assertEqual(ships[third]['max_hp'],160)
        self.assertEqual(ships[third]['temperature'],3)
        self.assertEqual(out['battle']['reward'],40);self.assertEqual(self.e.balance(self.p,'credits'),1040)

    def test_membership_and_fit_snapshot_fenced(self):
        s=self.begin()
        with self.e.transaction() as db:db.execute('UPDATE fleet_ships SET fitting_revision=fitting_revision+1 WHERE id=?',(self.escort,))
        with self.assertRaisesRegex(ValueError,'composition'):self.act(s)
        self.assertEqual(self.c.view(self.g,self.p,s['id']),s)

    def test_engagement_locks_all_ship_services(self):
        self.begin()
        for call in (
            lambda:self.roster.commission(self.g,self.p,self.fleet,self.body,'new',1,'ark-scout',FIT),
            lambda:self.roster.refit_ship(self.g,self.p,self.fleet,self.escort,self.body,'refit',1,'ark-scout',CARGO),
            lambda:self.roster.repair_ship(self.g,self.p,self.fleet,self.escort,self.body,'repair',0),
            lambda:self.travel.launch('jump',self.fleet,self.p,self.g,self.other,allowed={self.system,self.other}),
        ):
            with self.assertRaisesRegex(ValueError,'engaged'):call()

    def test_atomic_rollback_after_first_ship_save_and_reward(self):
        s=self.act(self.begin());before=self.members();credits=self.e.balance(self.p,'credits')
        original=roster.save_condition;calls=0
        def fail(*args):
            nonlocal calls
            original(*args);calls+=1
            if calls==1:raise RuntimeError('interrupted ship persistence')
        with patch.object(roster,'save_condition',side_effect=fail):
            with self.assertRaises(RuntimeError):self.act(s)
        self.assertEqual(self.members(),before);self.assertEqual(self.e.balance(self.p,'credits'),credits)
        self.assertEqual(self.c.view(self.g,self.p,s['id']),s)
        self.assertEqual(self.act(s)['state'],'won')

    def test_auto_batch_rollback_and_concurrent_retry(self):
        s=self.begin();before=self.members();original=self.c._advance_squadron;calls=0
        def fail(*args):
            nonlocal calls
            out=original(*args);calls+=1
            if calls==2:raise RuntimeError('interrupted batch')
            return out
        with patch.object(self.c,'_advance_squadron',side_effect=fail):
            with self.assertRaises(RuntimeError):self.auto(s,8,request='batch')
        self.assertEqual(self.members(),before);self.assertEqual(self.e.balance(self.p,'credits'),1000)
        self.assertEqual(self.c.view(self.g,self.p,s['id']),s)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:self.auto(s,8,request='batch'),range(8)))
        self.assertTrue(all(r==results[0] for r in results))
        self.assertEqual(self.e.balance(self.p,'credits'),1040)

    def test_manual_auto_race_accepts_one_revision(self):
        s=self.begin()
        def invoke(auto):
            try:return self.auto(s) if auto else self.act(s)
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(invoke,(False,True)))
        self.assertEqual(sum(r is not None for r in results),1)
        self.assertEqual(self.c.view(self.g,self.p,s['id'])['revision'],1)

    def test_frozen_history_after_individual_repair_and_refit(self):
        terminal=self.auto(self.begin(),8)['battle']
        for s in self.members():
            if s.hp<100 or s.temperature:
                self.roster.repair_ship(self.g,self.p,self.fleet,s.id,self.body,'repair-'+s.id,s.condition_revision)
        self.roster.refit_ship(self.g,self.p,self.fleet,self.escort,self.body,'refit',1,'ark-scout',CARGO)
        self.assertEqual(self.c.view(self.g,self.p,terminal['id']),terminal)
        self.assertEqual(self.begin(),terminal)

    def test_reward_cap_and_turn_limit(self):
        s=self.begin()
        with self.e.transaction() as db:
            db.execute("UPDATE balances SET amount=? WHERE owner=? AND resource='credits'",(MAX_AMOUNT-5,self.p))
        won=self.auto(s,8)['battle'];self.assertEqual(won['reward'],5)
        self.assertEqual(self.e.balance(self.p,'credits'),MAX_AMOUNT)
        ships=self.members()
        limit=self.c._project_squadron(ships,{'damage':9},48,{s.id:0 for s in ships},TURN_LIMIT-1,'vent')
        self.assertEqual(limit['state'],'withdrawn');self.assertEqual(limit['enemy_hp'],48)

    def test_damaged_ship_blocks_new_encounter_and_support_flagship_allowed(self):
        self.trusted_condition(self.escort,hp=49)
        with self.assertRaisesRegex(ValueError,'repair'):self.begin()
        self.trusted_condition(self.escort,hp=100)
        self.fit.refit(self.g,self.p,self.fleet,self.body,'support',1,'ark-scout',CARGO)
        a=self.act(self.begin())
        self.assertEqual(a['enemy_hp'],32)
        self.assertEqual(self.by_id(a)[self.flagship]['damage'],0)

    def test_existing_single_ship_encounter_keeps_v1_and_receipt(self):
        # Construct a genuine legacy battle before any escorts exist.
        with self.e.transaction() as db:
            db.execute('DELETE FROM fleet_ships WHERE fleet=?',(self.fleet,))
            db.execute('DELETE FROM fleet_rosters WHERE fleet=?',(self.fleet,))
        s=self.begin();self.assertNotIn('ships',s)
        a=self.act(s,request='old');self.assertEqual(a['hull_hp'],91)
        self.c=SpaceCombat(Economy(self.path))
        FleetRoster(self.e)
        self.assertEqual(self.act(s,request='old'),a)
        self.assertEqual(self.auto(a,8)['battle']['hull_hp'],82)
        with self.e.transaction() as db:
            spec=json.loads(db.execute('SELECT rules FROM space_encounters WHERE id=?',(s['id'],)).fetchone()[0])
        self.assertEqual(spec['version'],1)
        with self.assertRaisesRegex(ValueError,'squadron'):
            self.c.act(self.g,self.p,s['id'],'unsupported',3,'attack',{})


if __name__=='__main__':unittest.main()
