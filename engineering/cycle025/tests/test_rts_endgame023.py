"""Conservative end-of-match proof, ordinary combat priority and old rules.

Trusted fixtures isolate resource and production boundaries. They do not claim
that an unavailable factory or an inaccessible deposit can actually recover;
those are intentionally optimistic cases where the proof must decline a draw.
"""
import copy
import unittest

from pulsarark_lab.planetary_operations import Operation, UNITS
from pulsarark_lab import planetary_endgame, planetary_layout
from pulsarark_lab.battle_state import encode


def spawn(op, side, kind, pos, *, ready=None, hp=None, cargo=0):
    uid = op._add(side, kind, pos)
    entity = op.entities[uid]
    entity.ready = op.tick if ready is None else ready
    if hp is not None:
        entity.hp = hp
    entity.cargo = cargo
    if cargo:
        op.logistics_totals[side]['extracted'] += cargo
    return uid


def exhausted(*, ruleset=9, credits=20):
    op = Operation(ruleset=ruleset)
    op.credits = {'human': credits, 'android': credits}
    op.deposits = {pos: 0 for pos in op.deposits}
    return op


def production(op, *, ready=0, powered=True):
    if powered:
        spawn(op, 'human', 'generator', (4, 1))
    spawn(op, 'human', 'refinery', (1, 5))
    return spawn(op, 'human', 'factory', (4, 4), ready=ready)


def headquarters_finish(*, mutual=False):
    op = exhausted()
    hqs = {e.side: e for e in op.entities.values() if e.kind == 'hq'}
    hqs['android'].hp = 45
    x, y = hqs['android'].pos
    attacker = spawn(op, 'human', 'warden', (x - 1, y))
    op.command('human', attacker, 'attack', hqs['android'].id)
    if mutual:
        hqs['human'].hp = 45
        x, y = hqs['human'].pos
        defender = spawn(op, 'android', 'warden', (x + 2, y))
        op.command('android', defender, 'attack', hqs['human'].id)
    guard = spawn(op, 'human', 'scout', planetary_layout.zone_cells(op)[0])
    op.command('human', guard, 'hold', None)
    op.capture['human'] = 14
    op.step()
    return op


class EndgameProof023Tests(unittest.TestCase):
    def test_exhausted_sides_draw_only_on_a_trusted_tick(self):
        op = exhausted()
        before = encode(op)
        self.assertTrue(planetary_endgame.economic_stalemate(op))
        for side in ('human', 'android'):
            self.assertIsNone(op.view(side)['result'])
            self.assertIsNone(op.winner)
        self.assertEqual(encode(op), before)
        op.step()
        self.assertEqual(op.view('human')['result'],
                         {'winner': 'draw', 'reason': 'economic_stalemate', 'tick': 1})
        planetary_endgame.validate(op)

    def test_last_armed_units_can_die_and_prove_the_draw_in_the_same_tick(self):
        op = exhausted()
        for side, pos in (('human', (9, 10)), ('android', (10, 10))):
            unit = spawn(op, side, 'scout', pos, hp=14)
            op.command(side, unit, 'hold', None)
        self.assertFalse(planetary_endgame.economic_stalemate(op))
        op.step()
        self.assertEqual((op.winner, op.outcome_reason), ('draw', 'economic_stalemate'))
        self.assertFalse(any(e.kind == 'scout' for e in op.entities.values()))
        self.assertEqual(op.credits, {'human': 20, 'android': 20})
        planetary_endgame.validate(op)

    def test_unspent_cash_at_exact_cheapest_price_prevents_draw_for_either_side(self):
        for side in ('human', 'android'):
            for cash, expected in ((29, 'draw'), (30, None), (31, None)):
                with self.subTest(side=side, cash=cash):
                    op = exhausted(credits=0)
                    op.credits[side] = cash
                    op.step()
                    self.assertEqual(op.winner, expected)

    def test_loaded_cargo_counts_without_a_receiver_or_a_return_order(self):
        for side, pos in (('human', (5, 7)), ('android', (18, 16))):
            for amount, expected in ((29, 'draw'), (30, None)):
                with self.subTest(side=side, cargo=amount):
                    op = exhausted(credits=0)
                    carrier = spawn(op, side, 'harvester', pos, cargo=amount)
                    op.step()
                    self.assertEqual(op.winner, expected)
                    self.assertEqual(op.entities[carrier].cargo, amount)
                    self.assertEqual(op.credits[side], 0)

    def test_cash_and_cargo_add_together_including_multiple_live_carriers(self):
        for cash, expected in ((9, 'draw'), (10, None)):
            with self.subTest(cash=cash):
                op = exhausted(credits=0)
                op.credits['human'] = cash
                spawn(op, 'human', 'harvester', (5, 7), cargo=10)
                spawn(op, 'human', 'harvester', (6, 7), cargo=10)
                op.step()
                self.assertEqual(op.winner, expected)
                self.assertEqual(sum(e.cargo for e in op.entities.values()), 20)

    def test_all_remaining_ore_counts_even_without_miners_or_infrastructure(self):
        for ore, expected in ((9, 'draw'), (10, None), (11, None)):
            with self.subTest(ore=ore):
                op = exhausted()
                source = next(iter(op.deposits))
                op.deposits[source] = ore
                # A trusted impassable ring makes this an intentionally generous
                # upper bound; the proof does not attempt reachability analysis.
                op.blocked = frozenset(op._neighbors(source))
                op.step()
                self.assertEqual(op.winner, expected)
                self.assertEqual(op.deposits[source], ore)

    def test_shared_ore_is_optimistically_available_to_each_side(self):
        op = exhausted(credits=0)
        op.credits = {'human': 24, 'android': 23}
        op.deposits[next(iter(op.deposits))] = 6
        op.step()
        self.assertIsNone(op.winner)  # The human might still obtain exactly 30.
        self.assertEqual(op.credits, {'human': 24, 'android': 23})

    def test_any_living_armed_role_preserves_the_match_even_on_hold(self):
        for side in ('human', 'android'):
            for kind in ('scout', 'rover', 'warden'):
                with self.subTest(side=side, kind=kind):
                    op = exhausted(credits=0)
                    uid = spawn(op, side, kind, (5, 8), hp=1)
                    op.command(side, uid, 'hold', None)
                    op.step()
                    self.assertIsNone(op.winner)
                    self.assertEqual(op.entities[uid].hp, 1)

    def test_prepaid_armed_queue_prevents_draw_without_power_or_completed_factory(self):
        for kind in ('scout', 'rover', 'warden'):
            for ready, powered in ((0, False), (5, True)):
                with self.subTest(kind=kind, ready=ready, powered=powered):
                    op = exhausted(credits=0)
                    factory = production(op, ready=ready, powered=powered)
                    op.queues[factory] = [[kind, UNITS[kind][6]]]
                    op.step()
                    self.assertIsNone(op.winner)
                    self.assertEqual(op.queues[factory], [[kind, UNITS[kind][6]]])

    def test_prepaid_ready_army_waits_behind_mobile_exit_blockers(self):
        from pulsarark_lab.planetary_spatial import perimeter
        op = exhausted(credits=0)
        factory = production(op)
        for pos in perimeter(op, op.entities[factory]):
            if op._free(pos):
                spawn(op, 'human', 'harvester', pos)
        op.queues[factory] = [['scout', 0]]
        op.step()
        self.assertIsNone(op.winner)
        self.assertEqual(op.queues[factory], [['scout', 0]])

    def test_completed_production_precedes_the_stalemate_check(self):
        op = exhausted(credits=0)
        factory = production(op)
        op.queues[factory] = [['scout', 1]]
        op.step()
        self.assertIsNone(op.winner)
        self.assertEqual(op.queues[factory], [])
        self.assertEqual(sum(e.kind == 'scout' for e in op.entities.values()), 1)

    def test_prepaid_unarmed_unit_does_not_invent_money_when_ore_is_insufficient(self):
        op = exhausted(credits=0)
        factory = production(op)
        op.deposits[next(iter(op.deposits))] = 29
        op.queues[factory] = [['harvester', 1]]
        op.step()
        self.assertEqual(op.winner, 'draw')
        self.assertEqual(op.outcome_reason, 'economic_stalemate')
        self.assertEqual(sum(e.kind == 'harvester' for e in op.entities.values()), 1)
        self.assertEqual(sum(op.deposits.values()), 29)

    def test_unfinished_infrastructure_and_unpaid_plan_do_not_create_income(self):
        op = exhausted(credits=29)
        production(op, ready=9)
        op.production_plans['human'] = {'unit': 'warden', 'reason': 'siege_support', 'since_tick': 0}
        op.step()
        self.assertEqual((op.winner, op.outcome_reason), ('draw', 'economic_stalemate'))
        self.assertEqual(op.production_plans['human']['unit'], 'warden')
        self.assertEqual(op.credits['human'], 29)

    def test_damaged_harvester_can_keep_cargo_without_refund_or_disappearance(self):
        op = exhausted(credits=0)
        carrier = spawn(op, 'human', 'harvester', (5, 8), hp=1, cargo=20)
        op.step()
        self.assertEqual(op.winner, 'draw')
        self.assertEqual((op.entities[carrier].hp, op.entities[carrier].cargo), (1, 20))
        self.assertEqual(op.logistics_totals['human'], {'extracted': 20, 'delivered': 0, 'lost': 0})


class EndgameContract023Tests(unittest.TestCase):
    def test_public_result_is_a_fresh_minimal_value_for_both_observers(self):
        op = exhausted()
        op.step()
        before = encode(op)
        result = op.view('human')['result']
        self.assertEqual(set(result), {'winner', 'reason', 'tick'})
        self.assertEqual(result, op.view('android')['result'])
        result['reason'] = 'tampered'
        self.assertEqual(op.view('human')['result']['reason'], 'economic_stalemate')
        self.assertEqual(encode(op), before)

    def test_terminal_tick_and_state_are_frozen_and_commands_rejected(self):
        op = exhausted()
        carrier = spawn(op, 'human', 'harvester', (5, 8), cargo=20)
        op.credits['human'] = 0
        op.step()
        self.assertEqual(op.winner, 'draw')
        before = encode(op)
        for _ in range(4):
            op.step()
        with self.assertRaises(ValueError):
            op.command('human', carrier, 'move', (5, 9))
        with self.assertRaises(ValueError):
            op.build('android', 'generator', (20, 23))
        self.assertEqual(encode(op), before)
        self.assertEqual(op.finished_tick, 1)

    def test_headquarters_destruction_takes_priority_over_a_nearly_captured_point(self):
        for mutual in (False, True):
            with self.subTest(mutual=mutual):
                op = headquarters_finish(mutual=mutual)
                self.assertEqual(op.winner, 'draw' if mutual else 'human')
                self.assertEqual(op.outcome_reason, 'mutual_destruction' if mutual else 'hq_destroyed')
                self.assertEqual(op.capture['human'], 14)
                self.assertEqual(op.finished_tick, 1)
                planetary_endgame.validate(op)

    def test_objective_hold_reports_the_existing_fifteen_tick_victory(self):
        for side in ('human', 'android'):
            with self.subTest(side=side):
                op = exhausted(credits=0)
                uid = spawn(op, side, 'scout', planetary_layout.zone_cells(op)[0])
                op.command(side, uid, 'hold', None)
                for _ in range(14):
                    op.step()
                    self.assertIsNone(op.view(side)['result'])
                op.step()
                self.assertEqual(op.view(side)['result'],
                                 {'winner': side, 'reason': 'objective_captured', 'tick': 15})
                planetary_endgame.validate(op)

    def test_v8_and_earlier_keep_no_new_fields_or_automatic_economic_result(self):
        for version in (1, 2, 3, 4, 5, 6, 8):
            with self.subTest(version=version):
                op = exhausted(ruleset=version)
                for _ in range(3):
                    op.step()
                self.assertIsNone(op.winner)
                self.assertNotIn('result', op.view('human'))
                self.assertFalse(hasattr(op, 'outcome_reason'))
                self.assertFalse(hasattr(op, 'finished_tick'))
                self.assertNotIn('outcome_reason', encode(op))
                self.assertNotIn('finished_tick', encode(op))
        with self.assertRaises(ValueError):
            Operation(ruleset=7)

    def test_validator_does_not_complete_an_active_proof_eligible_checkpoint(self):
        op = exhausted()
        before = copy.deepcopy(op.__dict__)
        planetary_endgame.validate(op)
        self.assertEqual(op.__dict__, before)
        self.assertIsNone(op.winner)

    def test_validator_rejects_non_numeric_or_negative_proof_inputs(self):
        for attribute in ('credits', 'deposits'):
            for bad in (True, -1, 0.5, '0', None):
                with self.subTest(attribute=attribute, bad=bad):
                    op = exhausted()
                    target = getattr(op, attribute)
                    target[next(iter(target))] = bad
                    with self.assertRaises(ValueError):
                        planetary_endgame.validate(op)

    def test_validator_rejects_unknown_or_dangling_paid_production(self):
        for queue in ([['unknown', 1]], [['scout', True]], [['scout', -1]],
                      [['scout', 3]], [['scout']], {'kind': 'scout'}):
            with self.subTest(queue=queue):
                op = exhausted()
                factory = production(op)
                op.queues[factory] = queue
                with self.assertRaises(ValueError):
                    planetary_endgame.validate(op)
        op = exhausted()
        op.queues['missing-factory'] = [['scout', 0]]
        with self.assertRaises(ValueError):
            planetary_endgame.validate(op)

    def test_validator_rejects_forged_terminal_reason_or_tick(self):
        op = exhausted()
        op.step()
        for changes in ({'outcome_reason': 'timeout'}, {'outcome_reason': 'mutual_destruction'},
                        {'outcome_reason': None}, {'finished_tick': None}, {'finished_tick': True},
                        {'finished_tick': 0}, {'finished_tick': 2}, {'winner': 'human'}):
            with self.subTest(changes=changes):
                changed = copy.deepcopy(op)
                changed.__dict__.update(changes)
                with self.assertRaises(ValueError):
                    planetary_endgame.validate(changed)


if __name__ == '__main__':
    unittest.main()
