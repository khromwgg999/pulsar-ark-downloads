"""Reproducible ruleset-3 logistics report, with no production integration.

Run: python -m tools.rts_logistics_demo [--output NEW_FILE.json]
The output path is created exclusively: an existing file is never overwritten.

The ordinary walkthrough pays for its buildings and unit through normal public
commands. The separate geometry experiment deliberately uses trusted `_add`
fixtures: completed buildings, a preplaced miner and a controlled ore deposit.
It measures only the effect of refinery distance under otherwise equal inputs;
it is not a legal construction walkthrough, AI rating or player-balance result.
The eight auto matches retain the rocky/ice map IDs from cycle 016, now with
ruleset 3. Their private diagnostics are an offline report, never a client view.
"""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import SIDES, UNITS, Operation
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import planetary_autopilot, planetary_logistics


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _economy(op, initial_ore):
    """Assert both side-local and global conservation in the trusted report."""
    sides = {}
    for side in SIDES:
        totals = dict(op.logistics_totals[side])
        totals['held'] = sum(e.cargo for e in op.entities.values()
                             if e.side == side and e.kind == 'harvester')
        totals['conserved'] = (totals['extracted'] == totals['delivered']
                               + totals['lost'] + totals['held'])
        _require(totals['conserved'], f'{side} cargo conservation failed at {op.tick}')
        sides[side] = totals
    remaining = sum(op.deposits.values())
    accounted = remaining + sum(t['delivered'] + t['lost'] + t['held']
                                for t in sides.values())
    _require(accounted == initial_ore, f'global ore conservation failed at {op.tick}')
    return {'initial_ore': initial_ore, 'remaining_ore': remaining,
            'accounted_ore': accounted, 'conserved': True, 'sides': sides}


def ordinary_walkthrough():
    """No fixture mutations: use the normal paid base/production/order chain."""
    op = Operation(ruleset=3)
    initial_ore = sum(op.deposits.values())
    trace = []
    miner = None
    restored = None
    continuation_steps = 0

    def record(event, **details):
        view = op.view('human')
        selected = next((e for e in view['entities'] if e['id'] == miner), None)
        trace.append({'event': event, 'tick': op.tick,
                      'credits': op.credits['human'], 'energy': op.energy('human'),
                      'completed_buildings': op.catalogue('human')['completed_buildings'],
                      'source_remaining': op.deposits[(3, 3)],
                      'miner_position': selected['pos'] if selected else None,
                      'cargo': deepcopy(selected['cargo']) if selected else None,
                      'logistics': dict(view['logistics']), **details})
        _economy(op, initial_ore)

    def step(event):
        nonlocal continuation_steps
        op.step()
        if restored is not None:
            restored.step()
            continuation_steps += 1
            _require(encode(op) == encode(restored), 'checkpoint continuation diverged')
        record(event)

    record('initial')
    for kind, pos in (('generator', (1, 2)), ('refinery', (2, 1)),
                      ('factory', (2, 2))):
        uid = op.build('human', kind, pos)
        record('build_started', building=kind, entity_id=uid, position=pos)
        while op.entities[uid].ready > op.tick:
            step('construction_tick')
        record('build_completed', building=kind, entity_id=uid)
    refinery = next(e.id for e in op.entities.values()
                    if e.side == 'human' and e.kind == 'refinery')
    factory = next(e.id for e in op.entities.values()
                   if e.side == 'human' and e.kind == 'factory')
    op.train('human', factory, 'harvester')
    record('train_ordered', unit='harvester', factory=factory)
    for _ in range(10):
        step('production_tick')
        miner = next((e.id for e in op.entities.values()
                      if e.side == 'human' and e.kind == 'harvester'), None)
        if miner is not None:
            break
    _require(miner is not None, 'ordinary harvester did not finish production')
    record('harvester_produced', entity_id=miner)

    credits_before_mining = op.credits['human']
    op.command('human', miner, 'harvest', (3, 3))
    record('harvest_ordered', source=(3, 3))
    for _ in range(32):
        step('harvest_tick')
        _require(op.credits['human'] == credits_before_mining,
                 'extraction incorrectly credited the wallet')
        if op.entities[miner].cargo > 0:
            break
    amount = op.entities[miner].cargo
    _require(0 < amount < planetary_logistics.CAPACITY, 'expected a partial load')
    _require(op.logistics_totals['human']['delivered'] == 0,
             'resource was delivered before any unloading')
    record('partial_load_observed')

    op.command('human', miner, 'return', refinery)
    record('partial_return_ordered', refinery=refinery, returned_amount=amount)
    checkpoint = None
    for _ in range(48):
        step('return_tick')
        carrier = op.entities[miner]
        if carrier.cargo_state == 'unloading' and carrier.unload_remaining > 0:
            _require(op.credits['human'] == credits_before_mining,
                     'unloading credited resources before completion')
            if checkpoint is None:
                saved = encode(op)
                restored = decode(saved)
                _require(encode(restored) == saved, 'checkpoint round trip changed state')
                checkpoint = {'phase': 'unloading', 'tick': op.tick,
                              'cargo': carrier.cargo,
                              'unload_remaining': carrier.unload_remaining,
                              'sha256': hashlib.sha256(saved.encode()).hexdigest(),
                              'roundtrip_exact': True}
                record('checkpoint_restored_exactly')
        if op.logistics_totals['human']['delivered'] > 0:
            break
        _require(op.credits['human'] == credits_before_mining,
                 'return trip credited resources before delivery')
    _require(checkpoint is not None, 'no intermediate unloading checkpoint observed')
    _require(op.logistics_totals['human']['delivered'] == amount
             and op.credits['human'] == credits_before_mining + amount
             and op.entities[miner].cargo == 0, 'partial delivery was not credited exactly once')
    _require(op.entities[miner].harvest_target == (3, 3)
             and op.entities[miner].order == ('harvest', (3, 3)),
             'partial return did not resume the original source')
    record('delivery_credited_once_and_source_resumed')

    # Interrupt the next trip with a normal player move, then observe idle time.
    position = op.entities[miner].pos
    op.command('human', miner, 'move', position)
    restored.command('human', miner, 'move', position)
    _require(encode(op) == encode(restored), 'same post-restore command changed state')
    record('manual_move_interrupts_next_trip', destination=position)
    for _ in range(4):
        step('post_delivery_tick')
        _require(op.credits['human'] == credits_before_mining + amount
                 and op.logistics_totals['human']['delivered'] == amount,
                 'completed cargo was credited twice')
    checkpoint.update(continuation_steps=continuation_steps, continuation_exact=True,
                      final_sha256=hashlib.sha256(encode(op).encode()).hexdigest())
    return {'setup': 'ordinary_paid_build_train_and_command_methods',
            'opponent_controller': 'disabled_to_isolate_the_manual_economy',
            'source': (3, 3), 'returned_amount': amount,
            'credits_before_mining': credits_before_mining,
            'credits_after_delivery': op.credits['human'],
            'extraction_gives_no_credits': True, 'single_credit_after_unloading': True,
            'harvest_source_resumed_after_return': True,
            'checkpoint': checkpoint, 'trace': trace,
            'economy': _economy(op, initial_ore)}


def refinery_distance_experiment():
    """Trusted geometry fixture; only refinery position differs across runs."""
    source = (12, 10)
    miner_position = (12, 9)
    duration = 120
    ore = 600
    cases = []
    normalized_initial = None
    for name, refinery_position in (('near', (9, 10)), ('far', (2, 10))):
        op = Operation(ruleset=3)
        op.deposits = {source: ore}
        generator = op._add('human', 'generator', (1, 2))
        refinery = op._add('human', 'refinery', refinery_position)
        miner = op._add('human', 'harvester', miner_position)
        for uid in (generator, refinery, miner):
            op.entities[uid].ready = 0
        initial_credits = op.credits['human']
        normalized = json.loads(encode(op))
        for entity in normalized['entities']:
            if entity['id'] == refinery:
                entity['pos'] = None
        normalized = json.dumps(normalized, sort_keys=True, separators=(',', ':'))
        if normalized_initial is None:
            normalized_initial = normalized
        _require(normalized == normalized_initial,
                 'geometry inputs differ in more than the refinery position')
        op.command('human', miner, 'harvest', source)
        deliveries = []
        states = Counter()
        for _ in range(duration):
            before = op.logistics_totals['human']['delivered']
            op.step()
            _economy(op, ore)
            states[op.entities[miner].cargo_state] += 1
            after = op.logistics_totals['human']['delivered']
            if after != before:
                deliveries.append({'tick': op.tick, 'amount': after - before,
                                   'delivered_total': after})
        totals = _economy(op, ore)
        delivered = totals['sides']['human']['delivered']
        _require(op.tick == duration and op.winner is None, 'geometry duration changed')
        _require(op.credits['human'] - initial_credits == delivered,
                 'geometry wallet does not match physical deliveries')
        cases.append({'name': name, 'refinery_position': refinery_position,
                      'source_to_refinery_manhattan_distance':
                          abs(source[0] - refinery_position[0]) + abs(source[1] - refinery_position[1]),
                      'ticks': op.tick, 'initial_credits': initial_credits,
                      'final_credits': op.credits['human'],
                      'delivered_per_logical_tick': round(delivered / duration, 6),
                      'cargo_state_ticks': dict(sorted(states.items())),
                      'delivery_events': deliveries, 'economy': totals})
    return {'setup': 'trusted_isolated_geometry_fixture_not_a_legal_build_order',
            'fixture_mutations': ['one controlled ore deposit replaces the default deposits',
                                  'generator, refinery and harvester are added without payment via _add',
                                  'fixture entities start ready at tick zero'],
            'shared_inputs': {'ruleset': 3, 'map_size': 24, 'blocked': [],
                              'source': source, 'initial_ore': ore, 'ticks': duration,
                              'miner_position': miner_position, 'harvesters': 1,
                              'human_buildings': ['hq', 'generator', 'refinery'],
                              'initial_credits': 260,
                              'unit_and_building_stats': 'unchanged ruleset-3 catalogue',
                              'opponent_controller': 'disabled',
                              'orders': 'one ordinary harvest order; automatic transport thereafter'},
            'only_changed_input': 'human refinery position',
            'input_equality': {'checkpoint_fields_equal_after_normalizing_refinery_position': True,
                               'normalization': 'replace only that refinery entity position with null',
                               'normalized_checkpoint_sha256':
                                   hashlib.sha256(normalized_initial.encode()).hexdigest()},
            'cases': cases,
            'interpretation': 'Delivered ore over a fixed logical duration, including initial travel. '
                              'This isolates geometry, not AI skill, construction cost or player balance.'}


def auto_matches():
    matches = []
    for kind in ('rocky', 'ice'):
        for seed in range(4):
            body = f'auto014-{kind}-{seed}'
            op = operation_for(body, kind, ruleset=3)
            initial_ore = sum(op.deposits.values())
            produced = {side: Counter() for side in SIDES}
            purchases = {side: [] for side in SIDES}
            plans = {side: [] for side in SIDES}
            previous_plans = {side: None for side in SIDES}
            original_add = op._add
            original_train = op.train

            # Observation-only wrappers count actual births even when a newly
            # produced unit is destroyed later during the same authoritative tick.
            def observe_add(side, unit_kind, position):
                uid = original_add(side, unit_kind, position)
                if unit_kind in UNITS:
                    produced[side][unit_kind] += 1
                return uid

            def observe_train(side, factory, unit_kind):
                plan = deepcopy(op.production_plans.get(side))
                original_train(side, factory, unit_kind)
                purchases[side].append({'tick': op.tick, 'unit': unit_kind,
                                        'factory': factory, 'plan': plan,
                                        'cost': UNITS[unit_kind][0]})

            op._add = observe_add
            op.train = observe_train
            for _ in range(400):
                if op.winner is not None:
                    break
                planetary_autopilot.apply(op, 'auto')
                op.android_turn()
                for side in SIDES:
                    plan = op.production_plans.get(side)
                    if plan != previous_plans[side]:
                        plans[side].append({'observed_tick': op.tick,
                                            'plan': deepcopy(plan)})
                        previous_plans[side] = deepcopy(plan)
                op.step()
                _economy(op, initial_ore)
            economy = _economy(op, initial_ore)
            sides = {}
            for side in SIDES:
                sides[side] = {**economy['sides'][side], 'credits': op.credits[side],
                               'produced_units': dict(sorted(produced[side].items())),
                               'produced_types': sorted(produced[side]),
                               'successful_training_orders': purchases[side],
                               'pending_plan_changes': plans[side],
                               'final_plan': deepcopy(op.production_plans.get(side)),
                               'surviving_units': dict(sorted(Counter(
                                   e.kind for e in op.entities.values()
                                   if e.side == side and e.kind in UNITS).items())),
                               'pending_paid_queues': {
                                   uid: deepcopy(queue) for uid, queue in sorted(op.queues.items())
                                   if uid in op.entities and op.entities[uid].side == side and queue}}
            matches.append({'map_id': body, 'kind': kind, 'seed': seed, 'biome': op.biome,
                            'ruleset': 3, 'winner': op.winner or 'timeout', 'ticks': op.tick,
                            'capture': dict(op.capture), 'economy': economy, 'sides': sides,
                            'final_checkpoint_sha256': hashlib.sha256(encode(op).encode()).hexdigest()})
    return {'map_set': 'cycle-016 map IDs: rocky/ice, seeds 0..3', 'tick_limit': 400,
            'controller': 'same standard auto controller, normal prices and budgets for both sides',
            'observation': 'Private offline report. _add observes completed unit births; train observes '
                           'successful paid orders and their plans. Wrappers do not alter commands. '
                           'Pending plans are sampled after controller calls, before each world tick.',
            'matches': matches, 'outcomes': dict(sorted(Counter(m['winner'] for m in matches).items()))}


def run():
    return {'cycle': 17, 'ruleset': 3, 'report_version': 1,
            'scope': 'Deterministic reference-lab report; no production integration, graphical acceptance '
                     'or measured player-balance claim. Costs and durations remain experimental.',
            'logistics_catalogue': planetary_logistics.catalogue(),
            'ordinary_action_walkthrough': ordinary_walkthrough(),
            'isolated_refinery_distance_experiment': refinery_distance_experiment(),
            'full_auto_reference_matches': auto_matches()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Create a new JSON file; existing files are refused')
    args = parser.parse_args()
    if args.output is not None and args.output.exists():
        parser.error(f'output already exists: {args.output}')
    report = json.dumps(run(), ensure_ascii=False, indent=2, sort_keys=True) + '\n'
    if args.output is None:
        print(report, end='')
    else:
        try:
            with args.output.open('x', encoding='utf-8') as output:
                output.write(report)
        except OSError as error:
            parser.error(f'cannot create output: {error}')


if __name__ == '__main__':
    main()
