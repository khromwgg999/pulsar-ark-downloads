"""Paid inventory, backward compatibility and transaction boundaries."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import threading
import unittest
import test_space_combat013 as fixture
from pulsarark_lab.economy import Economy
from pulsarark_lab.fleet_fitting import FleetFitting, HULL_COST, MODULE_COST
from pulsarark_lab.fleet_roster import FleetRoster
from pulsarark_lab import fleet_roster_state as roster

FIT = fixture.FIT
FIT2 = fixture.FIT2
COST = HULL_COST['ark-scout'] + sum(MODULE_COST[m] for m in FIT)


class RosterTests(unittest.TestCase):
    def setUp(self):
        fixture.SpaceCombatTests.setUp(self)
        self.r = FleetRoster(self.e)
        with self.e.transaction() as db:
            db.execute("UPDATE balances SET amount=10000 WHERE owner='p' AND resource='ore'")

    def view(self):
        return self.r.view('g', 'p', 'fleet')

    def commission(self, request='escort', revision=0, fleet='fleet', slots=FIT):
        return self.r.commission('g', 'p', fleet, self.body, request, revision, 'ark-scout', slots)

    def repair_ship(self, ship, request='repair-ship'):
        return self.r.repair_ship('g', 'p', 'fleet', ship['id'], self.body, request, ship['condition']['revision'])

    def refit_ship(self, ship, request='refit-ship', slots=FIT2):
        return self.r.refit_ship('g', 'p', 'fleet', ship['id'], self.body, request, ship['fitting_revision'], 'ark-scout', slots)

    def damage(self, ship_id, hp=70, temperature=20):
        with self.e.transaction() as db:
            ship = next(s for s in roster.members(db, 'fleet') if s.id == ship_id)
            roster.save_condition(db, 'fleet', ship, hp, temperature)
        return next(s for s in self.view()['ships'] if s['id'] == ship_id)

    def test_legacy_flagship_is_lazy_read_without_rewrite(self):
        before = self.fit.view('g', 'p', 'fleet')
        with self.e.transaction() as db:
            db.execute("DELETE FROM fleet_condition WHERE fleet='fleet'")
        a = self.view()
        b = FleetRoster(Economy(self.path)).view('g', 'p', 'fleet')
        self.assertEqual(a, b)
        self.assertEqual(len(a['ships']), 1)
        self.assertTrue(a['ships'][0]['flagship'])
        self.assertEqual(a['ships'][0]['condition']['hp'], before['condition']['hp'])
        with self.e.transaction() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM fleet_rosters').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT count(*) FROM fleet_ships').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT count(*) FROM fleet_condition').fetchone()[0], 0)

    def test_commission_paid_once_preserves_flagship_and_restart(self):
        flagship = self.fit.view('g', 'p', 'fleet')
        ore = self.e.balance('p', 'ore')
        out = self.commission()
        self.assertEqual(out['cost'], COST)
        self.assertEqual(self.e.balance('p', 'ore'), ore - COST)
        self.assertEqual(self.commission(), out)
        self.assertEqual(self.fit.view('g', 'p', 'fleet'), flagship)
        self.assertEqual(FleetRoster(Economy(self.path)).view('g', 'p', 'fleet'), self.view())
        self.assertEqual(len(self.view()['ships']), 2)
        self.assertNotEqual(out['ship']['id'], self.view()['ships'][0]['id'])
        self.assertFalse(out['ship']['flagship'])

    def test_concurrent_identical_commission_is_one_purchase(self):
        before = self.e.balance('p', 'ore')
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: self.commission(), range(12)))
        self.assertTrue(all(r == results[0] for r in results))
        self.assertEqual(self.e.balance('p', 'ore'), before - COST)
        self.assertEqual(self.view()['revision'], 1)
        self.assertEqual(len(self.view()['ships']), 2)

    def test_concurrent_revision_competition_and_conflict(self):
        def submit(i):
            try:
                return self.commission('different-' + str(i))
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(submit, range(12)))
        self.assertEqual(sum(r is not None for r in results), 1)
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.commission('stale')
        self.commission('next', 1)
        with self.assertRaisesRegex(ValueError, 'conflict'):
            self.commission('next', 1, slots=FIT2)

    def test_capacity_counts_flagship_and_has_no_free_overflow(self):
        before = self.e.balance('p', 'ore')
        for rev in range(7):
            self.commission('ship-' + str(rev), rev)
        self.assertEqual(len(self.view()['ships']), 8)
        self.assertEqual(self.e.balance('p', 'ore'), before - 7 * COST)
        with self.assertRaisesRegex(ValueError, 'capacity'):
            self.commission('overflow', 7)
        self.assertEqual(len(self.view()['ships']), 8)
        self.assertEqual(self.view()['revision'], 7)

    def test_invalid_commands_cannot_mutate(self):
        before = self.view()
        ore = self.e.balance('p', 'ore')
        for revision, slots in ((True, FIT), (-1, FIT), (0, None), (0, [None] * 5), (0, [dict()] * 5)):
            with self.subTest(revision=revision, slots=slots), self.assertRaises(ValueError):
                self.commission('invalid', revision, slots=slots)
        self.assertEqual(self.view(), before)
        self.assertEqual(self.e.balance('p', 'ore'), ore)

    def test_auth_scope_ship_membership_and_unfitted_fleet(self):
        ship = self.commission()['ship']
        for fn in (lambda: self.r.view('g', 'q', 'fleet'),
                   lambda: self.r.view('elsewhere', 'p', 'fleet'),
                   lambda: self.r.repair_ship('g', 'q', 'fleet', ship['id'], self.body, 'steal', 0),
                   lambda: self.r.refit_ship('g', 'p', 'fleet', 'unknown', self.body, 'x', 0, 'ark-scout', FIT)):
            with self.assertRaises(ValueError):
                fn()
        self.assertEqual(self.r.view('g', 'p', 'other-fleet')['ships'], [])
        with self.assertRaisesRegex(ValueError, 'fitting'):
            self.commission('no-flagship', fleet='other-fleet')
        self.fit.refit('g', 'p', 'other-fleet', self.body, 'other-fit', 0, 'ark-scout', FIT)
        with self.assertRaisesRegex(ValueError, 'ship'):
            self.r.repair_ship('g', 'p', 'other-fleet', ship['id'], self.body, 'wrong-fleet', 0)

    def test_battle_locks_all_shipyard_mutations(self):
        ship = self.commission()['ship']
        before = self.view()
        self.c.begin('g', 'p', 'fleet', self.index)
        for fn in (lambda: self.commission('second', 1), lambda: self.refit_ship(ship), lambda: self.repair_ship(ship)):
            with self.assertRaisesRegex(ValueError, 'engaged'):
                fn()
        self.assertEqual(self.view(), before)
        self.assertEqual(self.commission()['ship'], ship)  # historical retry, no write

    def test_travel_locks_inventory_and_charges_whole_fleet(self):
        ship = self.commission()['ship']
        before = self.e.balance('p', 'fuel')
        trip = self.travel.launch('trip', 'fleet', 'p', 'g', self.other, allowed={self.system, self.other})
        self.assertEqual(trip.fuel, 2)
        self.assertEqual(self.e.balance('p', 'fuel'), before - 2)
        for fn in (lambda: self.commission('second', 1), lambda: self.refit_ship(ship), lambda: self.repair_ship(ship)):
            with self.assertRaisesRegex(ValueError, 'travelling'):
                fn()
        self.now += 1000
        self.travel.arrive('trip', 'p', 'g')
        with self.assertRaisesRegex(ValueError, 'system'):
            self.commission('remote-yard', 1)
        self.assertEqual(len(self.view()['ships']), 2)
        self.assertEqual(self.travel.location('fleet', 'p', 'g'), self.other)

    def test_insufficient_fleet_fuel_is_atomic(self):
        self.commission()
        self.e.transfer('drain', 'p', 'sink', 'fuel', 99)
        with self.assertRaisesRegex(ValueError, 'fuel'):
            self.travel.launch('no-fuel', 'fleet', 'p', 'g', self.other, allowed={self.system, self.other})
        self.assertEqual(self.travel.location('fleet', 'p', 'g'), self.system)
        self.assertEqual(self.e.balance('p', 'fuel'), 1)
        with self.e.transaction() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM journeys').fetchone()[0], 0)

    def test_historical_journey_retry_keeps_original_fuel(self):
        first = self.travel.launch('trip', 'fleet', 'p', 'g', self.other, allowed={self.system, self.other})
        self.now += 1000
        self.travel.arrive('trip', 'p', 'g')
        self.travel.launch('back', 'fleet', 'p', 'g', self.system, allowed={self.system, self.other})
        self.now += 1000
        self.travel.arrive('back', 'p', 'g')
        self.commission()
        fuel = self.e.balance('p', 'fuel')
        replay = self.travel.launch('trip', 'fleet', 'p', 'g', self.other, allowed={self.system, self.other})
        self.assertEqual(replay.fuel, first.fuel)
        self.assertEqual(replay.state, 'arrived')
        self.assertEqual(self.e.balance('p', 'fuel'), fuel)
        self.assertEqual(self.travel.location('fleet', 'p', 'g'), self.system)

    def test_launch_vs_commission_serializes_roster_and_fuel(self):
        barrier = threading.Barrier(2)
        def buy():
            barrier.wait()
            try:
                return self.commission()
            except ValueError as exc:
                return str(exc)
        def jump():
            barrier.wait()
            return self.travel.launch('race', 'fleet', 'p', 'g', self.other, allowed={self.system, self.other})
        with ThreadPoolExecutor(max_workers=2) as pool:
            purchase = pool.submit(buy)
            flight = pool.submit(jump)
            result, journey = purchase.result(), flight.result()
        self.assertEqual(journey.fuel, len(self.view()['ships']))
        self.assertEqual(self.e.balance('p', 'fuel'), 100 - journey.fuel)
        self.assertEqual(isinstance(result, dict), journey.fuel == 2)

    def test_shipyard_state_and_owner_are_checked(self):
        for state, owner in (('building', 'p'), ('active', 'q')):
            with self.e.transaction() as db:
                db.execute('UPDATE frontier_stations SET state=? WHERE body=?', (state, self.body))
                db.execute('UPDATE frontier_sites SET owner=? WHERE body=?', (owner, self.body))
            with self.assertRaisesRegex(ValueError, 'active owned'):
                self.commission()
        self.assertEqual(len(self.view()['ships']), 1)

    def test_individual_repair_charges_selected_ship_and_retains_other(self):
        escort = self.commission()['ship']
        flagship = self.view()['ships'][0]
        damaged = self.damage(escort['id'], 61)
        flagship = self.damage(flagship['id'], 88)
        before = self.e.balance('p', 'credits')
        result = self.repair_ship(damaged)
        self.assertEqual(result['cost'], 78)
        self.assertEqual(result['ship']['condition']['hp'], 100)
        self.assertEqual(result['ship']['condition']['temperature'], 0)
        self.assertEqual(self.view()['ships'][0], flagship)
        self.assertEqual(self.e.balance('p', 'credits'), before - 78)
        self.assertEqual(self.repair_ship(damaged), result)
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.repair_ship(damaged, 'stale')

    def test_thermal_service_and_flagship_compatibility(self):
        flagship = self.damage(self.view()['ships'][0]['id'], 100, 50)
        before = self.e.balance('p', 'credits')
        result = self.repair_ship(flagship)
        self.assertEqual(result['cost'], 0)
        self.assertEqual(self.e.balance('p', 'credits'), before)
        self.assertEqual(self.fit.view('g', 'p', 'fleet')['condition'], result['ship']['condition'])
        with self.assertRaisesRegex(ValueError, 'no repair'):
            self.repair_ship(result['ship'], 'unnecessary')

    def test_refit_one_ship_revision_cost_and_old_flagship_api(self):
        escort = self.commission()['ship']
        before = self.e.balance('p', 'ore')
        result = self.refit_ship(escort)
        self.assertEqual(result['ship']['slots'], list(FIT2))
        self.assertEqual(result['ship']['fitting_revision'], 2)
        self.assertEqual(self.e.balance('p', 'ore'), before - result['cost'])
        self.assertEqual(self.refit_ship(escort), result)
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.refit_ship(escort, 'stale')
        flag = self.view()['ships'][0]
        result = self.refit_ship(flag, 'flagship-refit')
        legacy = FleetFitting(Economy(self.path)).view('g', 'p', 'fleet')
        self.assertEqual(legacy['slots'], result['ship']['slots'])
        self.assertEqual(legacy['revision'], result['ship']['fitting_revision'])
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.fit.refit('g', 'p', 'fleet', self.body, 'old-client', 1, 'ark-scout', FIT)

    def test_damaged_refit_and_insufficient_repair_no_debits(self):
        escort = self.damage(self.commission()['ship']['id'])
        before = self.e.balance('p', 'ore')
        with self.assertRaisesRegex(ValueError, 'repair'):
            self.refit_ship(escort)
        self.assertEqual(self.e.balance('p', 'ore'), before)
        self.e.transfer('empty-credit', 'p', 'sink', 'credits', 1000)
        view = self.view()
        with self.assertRaisesRegex(ValueError, 'credits'):
            self.repair_ship(escort)
        self.assertEqual(self.view(), view)

    def test_receipt_failure_rolls_back_all_purchase_writes(self):
        before = self.view()
        ore = self.e.balance('p', 'ore')
        with self.e.transaction() as db:
            db.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON fleet_roster_requests BEGIN SELECT RAISE(ABORT,'disk fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.commission()
        self.assertEqual(self.view(), before)
        self.assertEqual(self.e.balance('p', 'ore'), ore)

    def test_receipt_failure_rolls_back_refit_and_repair(self):
        escort = self.commission()['ship']
        view = self.view()
        ore = self.e.balance('p', 'ore')
        with self.e.transaction() as db:
            db.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON fleet_roster_requests BEGIN SELECT RAISE(ABORT,'disk fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.refit_ship(escort)
        self.assertEqual(self.view(), view)
        self.assertEqual(self.e.balance('p', 'ore'), ore)
        damaged = self.damage(escort['id'])
        view = self.view()
        credits = self.e.balance('p', 'credits')
        with self.assertRaises(sqlite3.IntegrityError):
            self.repair_ship(damaged)
        self.assertEqual(self.view(), view)
        self.assertEqual(self.e.balance('p', 'credits'), credits)


if __name__ == '__main__':
    unittest.main()
