"""Reproduce RTS-019 base geometry, service queues and factory rally points.

Run: python -m tools.rts_base_demo [--output NEW_FILE.json]
Existing output files are refused. Persistent runs use disposable local SQLite.

The ordinary campaign walkthrough pays standard prices and faces the normal
opponent. Separate queue and factory-blockade fixtures explicitly disclose any
preplaced units or funded cargo. Eight ordinary auto matches check geometry and
resource accounting after every tick. This is laboratory evidence, not a player
balance estimate, graphical acceptance, or production integration.
"""
import argparse
from collections import Counter
from contextlib import closing
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from pulsarark_lab.battle_state import decode, encode
from pulsarark_lab.planetary_operations import SIDES, UNITS, Operation
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import planetary_autopilot, planetary_spatial as spatial
from tools.frontier_demo import FrontierDemoSession, PLAYER
from tools.rts_tactics_demo import _require, _digest, _economy, _stored_checkpoint, _settlements


def geometry(op):
    occupied = {}
    for entity in op.entities.values():
        for cell in spatial.cells(op, entity):
            _require(op._inside(cell), f'out-of-map footprint at tick {op.tick}')
            _require(cell not in op.blocked, f'terrain overlap at tick {op.tick}')
            _require(cell not in occupied, f'entity overlap at tick {op.tick}: {cell}')
            occupied[cell] = entity.id
    return {'entities': len(op.entities), 'occupied_cells': len(occupied),
            'inside_map': True, 'no_terrain_overlap': True, 'no_entity_overlap': True}


def _own_orders(view):
    return {e['id']: deepcopy(e.get('order')) for e in view['entities']
            if e['side'] == 'human' and e['kind'] in UNITS}


def persistent_walkthrough():
    with tempfile.TemporaryDirectory(prefix='pulsarark-base019-') as directory:
        path = Path(directory) / 'operation.db'
        shadow_path = Path(directory) / 'comparison.db'
        session = FrontierDemoSession(path, ruleset=5)
        shadow = None
        initial_owner = session.state()['frontier']['owner']
        initial_ore = sum(decode(_stored_checkpoint(session)).deposits.values())
        sequence = 0
        continued_steps = 0
        tracked = {}
        trace = []
        transitions = []
        rally_changes = []

        def compare():
            if shadow is not None:
                _require(session.state() == shadow.state(), 'resumed public battle differs from database copy')
                _require(_stored_checkpoint(session) == _stored_checkpoint(shadow),
                         'resumed private checkpoint differs from database copy')

        def record(event, **details):
            view = session.state()
            op = decode(_stored_checkpoint(session))
            _economy(op, initial_ore)
            geometry(op)
            public = {e['id']: e for e in view['entities']}
            trace.append({'event': event, 'tick': view['tick'], 'revision': view['revision'],
                          'control_mode': view['control_mode'], 'state': view['state'],
                          'credits': view['credits'], 'capture': dict(op.capture),
                          'logistics': dict(view['logistics']),
                          'tracked_entities': {role: deepcopy(public.get(uid)) for role, uid in tracked.items()},
                          **details})

        def submit(payload, event):
            nonlocal sequence
            sequence += 1
            request = {**payload, 'request_id': f'base019-{sequence}', 'revision': session.state()['revision']}
            session.action(request)
            if shadow is not None:
                shadow.action(request)
            compare()
            record(event)

        def step(event):
            nonlocal continued_steps
            session.step()
            if shadow is not None:
                shadow.step()
                continued_steps += 1
            compare()
            record(event)

        def mode(value):
            before = session.state()
            submit({'action': 'control', 'mode': value}, 'control_' + value)
            after = session.state()
            _require(before['tick'] == after['tick'] and before['credits'] == after['credits']
                     and before['entities'] == after['entities'], 'mode change advanced or changed the simulation')
            transitions.append({'from': before['control_mode'], 'to': value, 'tick': after['tick']})

        def rally(target):
            before = session.state()
            orders = _own_orders(before)
            submit({'action': 'command', 'unit': tracked['factory'], 'kind': 'rally', 'target': target},
                   'rally_cleared' if target is None else 'rally_set')
            after = session.state()
            _require(_own_orders(after) == orders and before['credits'] == after['credits'],
                     'rally edit changed an existing unit order or spent credits')
            rally_changes.append({'tick': after['tick'], 'target': target,
                                  'existing_orders': orders, 'existing_orders_unchanged': True})

        record('initial')
        for kind, pos, duration in (('generator', [0, 1], 2), ('refinery', [0, 3], 3), ('factory', [3, 0], 4)):
            submit({'action': 'build', 'kind': kind, 'pos': pos}, 'paid_build_' + kind)
            tracked[kind] = next(e['id'] for e in session.state()['entities']
                                 if e['side'] == 'human' and e['kind'] == kind)
            for _ in range(duration):
                step('construction_tick')
        rally([7, 4])
        for kind in ('harvester', 'scout'):
            submit({'action': 'train', 'factory': tracked['factory'], 'kind': kind}, 'paid_train_' + kind)
        _require(session.state()['credits'] == 10, 'ordinary paid base, miner and scout have unexpected cost')
        for _ in range(8):
            step('production_tick')
            miner = next((e for e in session.state()['entities'] if e['side'] == 'human' and e['kind'] == 'harvester'), None)
            if miner is not None:
                tracked['harvester'] = miner['id']
                break
        _require('harvester' in tracked and miner['order'] == {'kind': 'move', 'target': (7, 4)},
                 'the first paid carrier did not inherit the original rally point')
        rally([6, 3])
        for _ in range(8):
            step('production_tick')
            scout = next((e for e in session.state()['entities'] if e['side'] == 'human' and e['kind'] == 'scout'), None)
            if scout is not None:
                tracked['scout'] = scout['id']
                break
        _require('scout' in tracked and scout['order'] == {'kind': 'attack_move', 'target': (6, 3)},
                 'the second paid unit did not inherit the changed rally point')
        rally(None)
        submit({'action': 'command', 'unit': tracked['harvester'], 'kind': 'harvest', 'target': [3, 3]},
               'ordinary_harvest_order')
        for _ in range(100):
            step('mining_and_return_tick')
            view = session.state()
            miner = next((e for e in view['entities'] if e['id'] == tracked['harvester']), None)
            if miner is not None and miner.get('cargo', {}).get('unload_remaining') == 1:
                break
            _require(view['state'] == 'active', 'ordinary battle ended before its first observed service checkpoint')
        _require(miner is not None and miner['cargo']['unload_remaining'] == 1,
                 'ordinary paid miner never reached the middle of unloading')
        checkpoint = _stored_checkpoint(session)
        before = session.state()
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as source:
            with closing(sqlite3.connect(shadow_path)) as destination:
                source.backup(destination)
        shadow = FrontierDemoSession(shadow_path, resume=True)
        session = FrontierDemoSession(path, resume=True)
        _require(session.state() == before and _stored_checkpoint(session) == checkpoint,
                 'actual SQLite restart changed the service checkpoint')
        compare()
        record('mid_service_actual_restart_exact')
        checkpoint_details = {'tick': before['tick'], 'cargo': deepcopy(miner['cargo']),
                              'sha256': _digest(checkpoint), 'actual_restart_exact': True,
                              'comparison': 'Independent SQLite backup receives identical later ordinary commands and ticks.'}
        scout = next((e for e in session.state()['entities'] if e['id'] == tracked['scout']), None)
        _require(scout is not None, 'paid scout was lost before the control-mode demonstration')
        submit({'action': 'command', 'unit': tracked['scout'], 'kind': 'hold', 'target': None}, 'scout_hold')
        mode('assist')
        before_assist = session.state()
        for _ in range(3):
            step('assisted_service_tick')
            current = next(e for e in session.state()['entities'] if e['id'] == tracked['scout'])
            _require(current['order']['kind'] == 'hold', 'assistance replaced explicit hold')
        after_assist = session.state()
        delivered = after_assist['logistics']['delivered'] - before_assist['logistics']['delivered']
        _require(delivered > 0 and after_assist['credits'] - before_assist['credits'] == delivered,
                 'assistance spent credits or the observed service failed to deliver cargo')
        mode('manual')
        step('returned_manual_tick')
        mode('auto')
        for _ in range(400):
            if session.state()['state'] != 'active':
                break
            step('normal_auto_battle_tick')
        final = session.state()
        saved_final = _stored_checkpoint(session)
        _require(final['state'] in ('won', 'lost', 'draw', 'timeout'), 'persistent battle did not finish')
        expected_owner = PLAYER if final['state'] == 'won' else initial_owner
        _require(final['frontier']['owner'] == expected_owner, 'battle settlement assigned the wrong owner')
        events = _settlements(session)
        _require(events == ['battle_' + final['state']], 'battle settlement was duplicated or inconsistent')
        session.step()
        _require(session.state() == final and _stored_checkpoint(session) == saved_final
                 and _settlements(session) == events, 'completed battle changed on an additional tick')
        restarted = FrontierDemoSession(path, resume=True)
        _require(restarted.state() == final and _stored_checkpoint(restarted) == saved_final,
                 'completed battle changed after restart')
        checkpoint_details.update(compared_continuation_steps=continued_steps, continuation_exact=True)
        final_op = decode(saved_final)
        return {'setup': 'ordinary_paid_persistent_base_rally_mining_and_control_workflow',
                'opponent_controller': 'Normal android auto on every trusted session tick.',
                'costs': {'initial_credits': 260, 'after_base_miner_and_scout': 10,
                          'base': 185, 'harvester': 35, 'scout': 30},
                'rally_changes': rally_changes, 'checkpoint': checkpoint_details,
                'mode_transitions': transitions, 'assist_preserved_hold_and_spent_no_credits': True,
                'assist_delivery': delivered, 'trace': trace,
                'final': {'tick': final['tick'], 'outcome': final['state'], 'winner': final['winner'],
                          'credits': final['credits'], 'initial_owner': initial_owner,
                          'final_owner': final['frontier']['owner'], 'settlement_events': events,
                          'frozen_after_tick_and_restart': True, 'checkpoint_sha256': _digest(saved_final),
                          'economy': _economy(final_op, initial_ore), 'geometry': geometry(final_op)}}


def _placed(op, side, kind, pos):
    uid = op._add(side, kind, pos)
    op.entities[uid].ready = op.tick
    return op.entities[uid]


def _queue_fixture():
    op = Operation(ruleset=5)
    initial_ore = sum(op.deposits.values())
    refinery = _placed(op, 'human', 'refinery', (6, 6))
    carriers = []
    for pos, amount in (((5, 6), 7), ((6, 5), 11)):
        unit = _placed(op, 'human', 'harvester', pos)
        unit.cargo = amount
        op.deposits[(3, 3)] -= amount
        op.logistics_totals['human']['extracted'] += amount
        op.command('human', unit.id, 'return', refinery.id)
        carriers.append(unit)
    return op, initial_ore, refinery, carriers


def _queue_trace(op, initial_ore, refinery, carriers, event):
    return {'event': event, 'tick': op.tick, 'credits': op.credits['human'],
            'queue': list(op.refinery_queues.get(refinery.id, ())),
            'carriers': [{'id': e.id, 'position': e.pos, 'cargo': e.cargo,
                          'state': e.cargo_state, 'unload_remaining': e.unload_remaining,
                          'order': e.order} for e in carriers],
            'economy': _economy(op, initial_ore), 'geometry': geometry(op)}


def queue_fixtures():
    cases = []
    for name in ('two_arrivals_one_slot', 'partial_unload_power_pause', 'stop_head_then_return'):
        op, initial_ore, refinery, carriers = _queue_fixture()
        extra_mutations = []
        if name == 'partial_unload_power_pause':
            _placed(op, 'human', 'factory', (10, 10))
            generator = _placed(op, 'human', 'generator', (4, 4))
            extra_mutations += ['factory and generator preplaced without payment',
                                'generator removed after the first unload tick to isolate a power outage']
        trace = [_queue_trace(op, initial_ore, refinery, carriers, 'initial')]

        def step(event):
            op.step()
            trace.append(_queue_trace(op, initial_ore, refinery, carriers, event))

        step('first_service_tick')
        _require([e.unload_remaining for e in carriers] == [1, 0], 'more than one initial carrier is unloading')
        if name == 'partial_unload_power_pause':
            del op.entities[generator.id]
            for _ in range(3):
                step('powerless_tick')
                _require(carriers[0].unload_remaining == 1 and op.credits['human'] == 260,
                         'power outage advanced service or changed credits')
            op.build('human', 'generator', (0, 1))
            trace.append(_queue_trace(op, initial_ore, refinery, carriers, 'paid_generator_replacement'))
        elif name == 'stop_head_then_return':
            op.command('human', carriers[0].id, 'stop', None)
            _require(op.refinery_queues[refinery.id] == [carriers[1].id], 'stop did not release the service head')
            _require(carriers[0].cargo == 7 and carriers[0].unload_remaining == 0, 'stop lost cargo or retained progress')
            trace.append(_queue_trace(op, initial_ore, refinery, carriers, 'stopped_head'))
            step('next_head_first_tick')
            step('next_head_finished')
            _require(op.credits['human'] == 271 and carriers[0].cargo == 7, 'stopped cargo was sold')
            op.command('human', carriers[0].id, 'return', refinery.id)
            trace.append(_queue_trace(op, initial_ore, refinery, carriers, 'explicit_return_after_stop'))
        for _ in range(12):
            if all(e.cargo == 0 for e in carriers):
                break
            step('service_tick')
        _require(all(e.cargo == 0 for e in carriers), 'queue fixture did not finish its actual deliveries')
        expected = 238 if name == 'partial_unload_power_pause' else 278
        _require(op.credits['human'] == expected and op.logistics_totals['human']['delivered'] == 18,
                 'queue fixture credited cargo incorrectly')
        for _ in range(2):
            step('after_completion_tick')
        _require(op.credits['human'] == expected, 'completed queue paid twice')
        cases.append({'name': name, 'extra_fixture_mutations': extra_mutations,
                      'trace': trace, 'final_credits': op.credits['human'],
                      'checkpoint_sha256': _digest(encode(op))})
    return {'setup': 'isolated_service_fixtures_not_ordinary_build_orders', 'controllers': 'disabled',
            'fixture_mutations': ['one refinery and two ready harvesters preplaced without payment',
                                  'cargo 7 and 11 transferred directly from finite ore into carriers and extracted totals'],
            'ordinary_actions': 'Return, Stop, ticks and a paid replacement generator use ordinary operation APIs.',
            'cases': cases}


def blocked_factory_fixture():
    op = Operation(ruleset=5)
    initial_ore = sum(op.deposits.values())
    for kind, pos, duration in (('generator', (0, 1), 2), ('refinery', (0, 3), 3), ('factory', (3, 0), 4)):
        uid = op.build('human', kind, pos)
        for _ in range(duration):
            op.step()
        if kind == 'factory':
            factory = op.entities[uid]
    op.command('human', factory.id, 'rally', (7, 4))
    op.train('human', factory.id, 'scout')
    blockers = {}
    for cell in spatial.factory_exit_cells(op, factory):
        unit = _placed(op, 'human', 'harvester', cell)
        op.command('human', unit.id, 'stop', None)
        blockers[cell] = unit.id
    _require(not spatial.factory_exit_cells(op, factory), 'factory fixture did not block every exit')
    _require(op._free((2, 0)), 'the isolated pocket must remain physically free in this fixture')
    trace = []
    restored = None
    compared = 0

    def record(event):
        trace.append({'event': event, 'tick': op.tick, 'credits': op.credits['human'],
                      'paid_queue': deepcopy(op.queues.get(factory.id, [])),
                      'production_state': spatial.factory_view(op, op.entities[factory.id]),
                      'scouts': [{'id': e.id, 'position': e.pos, 'order': e.order, 'ready': e.ready}
                                 for e in op.entities.values() if e.side == 'human' and e.kind == 'scout'],
                      'economy': _economy(op, initial_ore), 'geometry': geometry(op)})

    def step(event):
        nonlocal compared
        op.step()
        if restored is not None:
            restored.step()
            compared += 1
            _require(encode(op) == encode(restored), 'blocked factory resumed continuation differs')
        record(event)

    record('paid_queue_and_explicit_mobile_blockade')
    for _ in range(5):
        step('blocked_countdown_tick')
    _require(op.queues[factory.id] == [['scout', 0]] and op.credits['human'] == 45,
             'blocked production consumed, refunded or duplicated its paid queue')
    saved = encode(op)
    restored = decode(saved)
    _require(encode(restored) == saved, 'blocked paid queue did not restore exactly')
    record('blocked_queue_checkpoint_restored')
    step('still_blocked_after_restore')
    blocker = blockers[(6, 1)]
    for sim in (op, restored):
        sim.command('human', blocker, 'move', (7, 1))
    record('ordinary_move_opens_exit')
    step('blocker_moves_after_production_phase')
    _require(op.queues[factory.id] == [['scout', 0]], 'unit spawned before the exit was actually free')
    step('single_paid_unit_exits_factory')
    scouts = [e for e in op.entities.values() if e.side == 'human' and e.kind == 'scout']
    _require(len(scouts) == 1 and scouts[0].order == ('attack_move', (7, 4)),
             'opened factory did not release exactly one unit with its rally order')
    for _ in range(6):
        step('rally_continuation_tick')
    _require(sum(e.kind == 'scout' and e.side == 'human' for e in op.entities.values()) == 1
             and not op.queues[factory.id] and op.credits['human'] == 45,
             'factory retry duplicated production or changed paid costs')
    return {'setup': 'isolated_paid_factory_with_explicit_temporary_mobile_blockade',
            'controllers': 'disabled to isolate exit scheduling',
            'paid_costs': {'starting_credits': 260, 'base': 185, 'scout': 30, 'remaining_credits': 45},
            'fixture_mutations': ['ready empty harvesters preplaced without payment on every initially usable exit connected to the rally point; isolated pocket (2,0) remains free'],
            'free_isolated_pocket': {'cell': (2, 0), 'physically_free': True, 'eligible_factory_exit': False},
            'blockers': [{'position': pos, 'unit': uid} for pos, uid in sorted(blockers.items())],
            'release': {'unit': blocker, 'ordinary_move_target': (7, 1)},
            'checkpoint': {'tick': json.loads(saved)['tick'], 'sha256': _digest(saved),
                           'restored_exact': True, 'compared_continuation_steps': compared},
            'exactly_one_paid_scout_spawned': True, 'no_additional_debit_or_refund': True,
            'trace': trace, 'final_checkpoint_sha256': _digest(encode(op))}


def auto_matches():
    matches = []
    for kind in ('rocky', 'ice'):
        for seed in range(4):
            body = f'auto014-{kind}-{seed}'
            op = operation_for(body, kind, ruleset=5)
            initial_ore = sum(op.deposits.values())
            produced = {side: Counter() for side in SIDES}
            purchases = {side: [] for side in SIDES}
            plans = {side: [] for side in SIDES}
            prior_plans = {side: None for side in SIDES}
            original_add, original_train = op._add, op.train

            def observe_add(side, unit_kind, position):
                uid = original_add(side, unit_kind, position)
                if unit_kind in UNITS:
                    produced[side][unit_kind] += 1
                return uid

            def observe_train(side, factory, unit_kind):
                plan = deepcopy(op.production_plans.get(side))
                result = original_train(side, factory, unit_kind)
                purchases[side].append({'tick': op.tick, 'factory': factory, 'unit': unit_kind,
                                        'cost': UNITS[unit_kind][0], 'plan': plan})
                return result

            op._add, op.train = observe_add, observe_train
            geometry(op)
            checked_ticks = 0
            maximum_queue_length = 0
            for _ in range(400):
                if op.winner is not None:
                    break
                planetary_autopilot.apply(op, 'auto')
                op.android_turn()
                for side in SIDES:
                    current = op.production_plans.get(side)
                    if current != prior_plans[side]:
                        plans[side].append({'observed_tick': op.tick, 'plan': deepcopy(current)})
                        prior_plans[side] = deepcopy(current)
                op.step()
                geometry(op)
                _economy(op, initial_ore)
                checked_ticks += 1
                maximum_queue_length = max(maximum_queue_length,
                                           max((len(q) for q in op.refinery_queues.values()), default=0))
            economy = _economy(op, initial_ore)
            sides = {}
            for side in SIDES:
                sides[side] = {**economy['sides'][side], 'credits': op.credits[side],
                               'produced_units': dict(sorted(produced[side].items())),
                               'produced_types': sorted(produced[side]),
                               'successful_training_orders': purchases[side],
                               'production_plan_changes': plans[side],
                               'final_plan': deepcopy(op.production_plans.get(side)),
                               'rally_points': {uid: pos for uid, pos in sorted(op.rally_points.items())
                                                if uid in op.entities and op.entities[uid].side == side},
                               'pending_paid_queues': {uid: deepcopy(q) for uid, q in sorted(op.queues.items())
                                                       if uid in op.entities and op.entities[uid].side == side and q},
                               'surviving_units': dict(sorted(Counter(e.kind for e in op.entities.values()
                                                                    if e.side == side and e.kind in UNITS).items()))}
            matches.append({'map_id': body, 'kind': kind, 'seed': seed, 'biome': op.biome,
                            'ruleset': 5, 'winner': op.winner,
                            'diagnostic_status': 'finished' if op.winner is not None else 'tick_limit_reached',
                            'ticks': op.tick, 'capture': dict(op.capture), 'economy': economy,
                            'geometry': geometry(op), 'invariants_checked_after_ticks': checked_ticks,
                            'maximum_observed_refinery_queue': maximum_queue_length,
                            'sides': sides, 'final_checkpoint_sha256': _digest(encode(op))})
    return {'map_set': 'unchanged auto014 rocky/ice IDs, seeds 0..3', 'tick_limit': 400,
            'controller': 'Same v5 controller on both sides, normal prices, ordinary commands and per-side budget.',
            'observation': 'Wrappers record actual births and successful paid training only; simulation decisions are unchanged.',
            'scope': 'Fixed diagnostic maps, not a balance estimate against human players.',
            'matches': matches,
            'outcomes': dict(sorted(Counter(m['winner'] or 'tick_limit_reached' for m in matches).items()))}


def legacy_018_verification():
    from tools.rts_tactics_demo import run as run_018
    raw = (json.dumps(run_018(), ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()
    digest = hashlib.sha256(raw).hexdigest()
    expected = 'd70195e956f0cf9aba945078b5846c1a9535bceb80dc29276d83cf1c0794f205'
    _require(len(raw) == 221160 and digest == expected, 'published 018 scenario report changed')
    return {'scenario': 'unchanged tools.rts_tactics_demo.run()', 'rulesets': [3, 4],
            'bytes': len(raw), 'sha256': digest, 'matches_published_018_report': True}


def run():
    return {'cycle': 19, 'ruleset': 5, 'report_version': 1,
            'scope': 'Deterministic reference-lab evidence. Ordinary paid play and trusted fixtures are explicitly separate.',
            'ordinary_persistent_base_walkthrough': persistent_walkthrough(),
            'isolated_refinery_queue_fixtures': queue_fixtures(),
            'isolated_blocked_factory_fixture': blocked_factory_fixture(),
            'full_auto_reference_matches': auto_matches(),
            'legacy_018_scenario_verification': legacy_018_verification()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Create a new JSON file; refuse an existing path')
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
