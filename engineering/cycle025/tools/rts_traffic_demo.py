"""Reproduce RTS-020 deployment, simultaneous traffic and persistent commands.

Run: python -m tools.rts_traffic_demo [--output NEW_FILE.json]
Output paths are exclusive. Persistent play uses disposable local SQLite files.

The paid campaign walkthrough uses ordinary commands and the normal opponent.
Isolated movement fixtures disclose free units and authored corridor terrain.
The seat-exchange diagnostic explicitly changes ownership only in its fixture.
Eight ordinary auto matches retain normal prices, stats and the 400-tick limit;
timeouts and one-sided outcomes are reported without changing the simulation.
These are laboratory diagnostics, not a balance estimate or graphical review.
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
from pulsarark_lab.planetary_operations import SIDES, UNITS, BUILDINGS, Operation
from pulsarark_lab.planetary_terrain import operation_for
from pulsarark_lab import planetary_autopilot as ai, planetary_layout as layout
from tools.frontier_demo import FrontierDemoSession, PLAYER
from tools.rts_base_demo import geometry
from tools.rts_tactics_demo import _require, _digest, _economy, _stored_checkpoint, _settlements


def _check_tick(op, initial_ore, prior_positions=None):
    """Observe conservation and actual geometry without altering decisions."""
    shape = geometry(op)
    economy = _economy(op, initial_ore)
    moved = 0
    if prior_positions is not None:
        for uid, before in prior_positions.items():
            entity = op.entities.get(uid)
            if entity is not None and entity.kind in UNITS:
                distance = op._distance(before, entity.pos)
                _require(distance <= 1, 'unit moved more than one cardinal cell')
                moved += distance == 1
    _require(all(value >= 0 for value in op.credits.values()), 'negative battle wallet')
    return {'geometry': shape, 'economy': economy, 'moved_units': moved}


def persistent_walkthrough():
    """Pay all assets, mine, save a real blocked order and finish the battle."""
    with tempfile.TemporaryDirectory(prefix='pulsarark-traffic020-') as directory:
        path = Path(directory) / 'operation.db'
        comparison_path = Path(directory) / 'comparison.db'
        session = FrontierDemoSession(path, ruleset=6)
        comparison = None
        initial_owner = session.state()['frontier']['owner']
        initial_ore = sum(decode(_stored_checkpoint(session)).deposits.values())
        _require(initial_ore == 460, 'v6 resource total changed')
        sequence = 0
        continued_steps = 0
        tracked = {}
        trace = []
        transitions = []

        def compare():
            if comparison is not None:
                _require(session.state() == comparison.state(), 'resumed public state diverged')
                _require(_stored_checkpoint(session) == _stored_checkpoint(comparison),
                         'resumed checkpoint diverged from independent database copy')

        def record(event, **details):
            view = session.state()
            op = decode(_stored_checkpoint(session))
            _check_tick(op, initial_ore)
            public = {entity['id']: entity for entity in view['entities']}
            trace.append({'event': event, 'tick': view['tick'], 'revision': view['revision'],
                          'state': view['state'], 'mode': view['control_mode'],
                          'credits': view['credits'], 'logistics': deepcopy(view['logistics']),
                          'capture': dict(op.capture),
                          'traffic_wait': dict(op.traffic_wait),
                          'tracked': {role: deepcopy(public.get(uid)) for role, uid in tracked.items()},
                          **details})

        def submit(payload, event):
            nonlocal sequence
            sequence += 1
            request = {**payload, 'request_id': f'traffic020-{sequence}',
                       'revision': session.state()['revision']}
            session.action(request)
            if comparison is not None:comparison.action(request)
            compare();record(event)
            return request

        def retry(request, event):
            before = session.state();checkpoint = _stored_checkpoint(session)
            response = session.action(request)
            if comparison is not None:comparison.action(request)
            compare()
            _require(response == before and session.state() == before
                     and _stored_checkpoint(session) == checkpoint,
                     'receipt retry changed state or returned an obsolete projection')
            record(event, returned_current_projection=True)

        def step(event):
            nonlocal continued_steps
            before = decode(_stored_checkpoint(session))
            positions = {uid: entity.pos for uid, entity in before.entities.items()}
            session.step()
            if comparison is not None:
                comparison.step();continued_steps += 1
            compare()
            _check_tick(decode(_stored_checkpoint(session)), initial_ore, positions)
            record(event)

        def mode(value):
            before = session.state()
            submit({'action': 'control', 'mode': value}, 'control_' + value)
            after = session.state()
            _require(before['tick'] == after['tick'] and before['credits'] == after['credits']
                     and before['entities'] == after['entities'], 'control change advanced simulation')
            transitions.append({'from': before['control_mode'], 'to': value, 'tick': after['tick']})

        record('initial')
        for kind, pos, duration in (('generator', [0, 1], 2), ('refinery', [0, 3], 3),
                                    ('factory', [3, 0], 4)):
            submit({'action': 'build', 'kind': kind, 'pos': pos}, 'paid_build_' + kind)
            tracked[kind] = next(e['id'] for e in session.state()['entities']
                                 if e['side'] == 'human' and e['kind'] == kind)
            for _ in range(duration):step('construction_tick')
        submit({'action': 'command', 'unit': tracked['factory'], 'kind': 'rally', 'target': [6, 3]},
               'ordinary_factory_rally')
        for kind in ('harvester', 'scout'):
            submit({'action': 'train', 'factory': tracked['factory'], 'kind': kind}, 'paid_train_' + kind)
        _require(session.state()['credits'] == 10, 'paid base/miner/scout cost changed')
        for _ in range(12):
            step('paid_production_tick')
            for kind in ('harvester', 'scout'):
                found = next((e for e in session.state()['entities']
                              if e['side'] == 'human' and e['kind'] == kind), None)
                if found is not None:tracked[kind] = found['id']
            if 'scout' in tracked:break
        _require('harvester' in tracked and 'scout' in tracked, 'paid units did not exit the factory')
        submit({'action': 'command', 'unit': tracked['scout'], 'kind': 'hold', 'target': None},
               'ordinary_scout_hold')
        submit({'action': 'command', 'unit': tracked['harvester'], 'kind': 'harvest', 'target': [3, 3]},
               'ordinary_harvest_order')
        for _ in range(80):
            step('real_mining_and_delivery_tick')
            if session.state()['logistics']['delivered'] > 0:break
            _require(session.state()['state'] == 'active', 'ordinary battle ended before first delivery')
        first_delivery = {'tick': session.state()['tick'], 'amount': session.state()['logistics']['delivered']}
        _require(first_delivery['amount'] > 0, 'ordinary miner never delivered resource')
        view = session.state()
        scout_position = next(e['pos'] for e in view['entities'] if e['id'] == tracked['scout'])
        blocked_request = submit({'action': 'command', 'unit': tracked['harvester'],
                                  'kind': 'move', 'target': list(scout_position)}, 'ordinary_blocked_move')
        for _ in range(2):step('stationary_friend_blocks_move')
        checkpoint = _stored_checkpoint(session);before_restart = session.state()
        op = decode(checkpoint)
        _require(op.traffic_wait.get(tracked['harvester'], 0) >= 2, 'ordinary move did not retain waiting age')
        _require(op.entities[tracked['scout']].pos == tuple(scout_position), 'stationary scout was pushed')
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as source:
            with closing(sqlite3.connect(comparison_path)) as destination:source.backup(destination)
        comparison = FrontierDemoSession(comparison_path, resume=True)
        session = FrontierDemoSession(path, resume=True)
        _require(session.state() == before_restart and _stored_checkpoint(session) == checkpoint,
                 'actual SQLite reopen changed the saved movement wait')
        compare();record('actual_sqlite_resume_with_wait')
        restored = {'tick': op.tick, 'waiting_unit': tracked['harvester'],
                    'waiting_ticks': op.traffic_wait[tracked['harvester']],
                    'checkpoint_sha256': _digest(checkpoint), 'actual_restart_exact': True,
                    'comparison': 'Independent SQLite backup receives identical subsequent ordinary commands and ticks.'}
        retry(blocked_request, 'retry_saved_request_returns_current_wait')
        for _ in range(2):step('resumed_wait_tick')
        before_move = decode(_stored_checkpoint(session)).entities[tracked['harvester']].pos
        submit({'action': 'command', 'unit': tracked['scout'], 'kind': 'move', 'target': [7, 1]},
               'ordinary_order_releases_blocker')
        step('saved_move_makes_progress')
        after_move = decode(_stored_checkpoint(session))
        _require(after_move.entities[tracked['harvester']].pos != before_move
                 and tracked['harvester'] not in after_move.traffic_wait,
                 'saved move failed to progress after the blocker received a move order')
        submit({'action': 'command', 'unit': tracked['harvester'], 'kind': 'harvest', 'target': [3, 3]},
               'new_harvest_intent')
        retry(blocked_request, 'old_retry_does_not_restore_old_move')
        _require(decode(_stored_checkpoint(session)).entities[tracked['harvester']].order == ('harvest', (3, 3)),
                 'retry restored an obsolete blocked movement order')
        submit({'action': 'command', 'unit': tracked['scout'], 'kind': 'hold', 'target': None}, 'renewed_scout_hold')
        mode('assist')
        before_assist = session.state()
        for _ in range(3):
            step('assisted_delivery_tick')
            scout = next(e for e in session.state()['entities'] if e['id'] == tracked['scout'])
            _require(scout['order']['kind'] == 'hold', 'assist replaced explicit hold')
        after_assist = session.state()
        delivered = after_assist['logistics']['delivered'] - before_assist['logistics']['delivered']
        _require(after_assist['credits'] - before_assist['credits'] == delivered,
                 'assistance spent money or delivery was accounted twice')
        mode('manual');step('manual_resumed_tick');mode('auto')
        for _ in range(400):
            if session.state()['state'] != 'active':break
            step('ordinary_auto_battle_tick')
        final = session.state();saved_final = _stored_checkpoint(session)
        _require(final['state'] in ('won', 'lost', 'draw', 'timeout'), 'persistent battle did not settle')
        _require(final['frontier']['owner'] == (PLAYER if final['state'] == 'won' else initial_owner),
                 'settlement assigned the wrong owner')
        events = _settlements(session)
        _require(events == ['battle_' + final['state']], 'settlement was missing or duplicated')
        session.step()
        _require(session.state() == final and _stored_checkpoint(session) == saved_final
                 and _settlements(session) == events, 'completed battle changed after an additional tick')
        restarted = FrontierDemoSession(path, resume=True)
        _require(restarted.state() == final and _stored_checkpoint(restarted) == saved_final,
                 'completed battle changed after reopen')
        restored.update(compared_continuation_steps=continued_steps, continuation_exact=True)
        return {'setup': 'Ordinary paid base, normal mining, command-created stationary blockage and normal opponent.',
                'free_units_or_checkpoint_injection': False,
                'costs': {'initial_credits': 260, 'base': 185, 'harvester': 35, 'scout': 30,
                          'remaining_after_purchases': 10},
                'first_delivery': first_delivery, 'wait_checkpoint': restored,
                'stationary_friend_not_pushed': True, 'saved_wait_released_by_ordinary_move': True,
                'retry_after_reopen_and_new_order_returns_current_state': True,
                'control_transitions': transitions, 'assist_preserved_hold_and_spent_nothing': True,
                'assist_delivered': delivered, 'trace': trace,
                'final': {'tick': final['tick'], 'outcome': final['state'], 'winner': final['winner'],
                          'initial_owner': initial_owner, 'final_owner': final['frontier']['owner'],
                          'events': events, 'frozen_after_step_and_reopen': True,
                          'checkpoint_sha256': _digest(saved_final),
                          **_check_tick(decode(saved_final), initial_ore)}}


def _fixture_units(op, specifications):
    result = []
    for side, kind, position in specifications:
        uid = op._add(side, kind, position)
        op.entities[uid].ready = op.tick
        result.append(uid)
    return result


def _movement_record(op, ids):
    return {'tick': op.tick, 'units': {uid: {'position': op.entities[uid].pos,
                                           'order': op.entities[uid].order,
                                           'waiting_ticks': op.traffic_wait.get(uid, 0)} for uid in ids}}


def movement_fixtures():
    """Small authoritative fixtures; every extra unit is explicitly unpaid."""
    cases = []

    def execute(name, specifications, goals, *, blocked=(), steps=3, release=None):
        op = Operation(ruleset=6, blocked=blocked)
        ids = _fixture_units(op, specifications)
        for uid, (kind, target) in zip(ids, goals):op.command(op.entities[uid].side, uid, kind, target)
        initial = _movement_record(op, ids)
        trace = [initial]
        initial_ore = sum(op.deposits.values())
        prior = {uid: op.entities[uid].pos for uid in ids}
        for _ in range(steps):
            op.step();_check_tick(op, initial_ore, prior)
            current = {uid: op.entities[uid].pos for uid in ids}
            for i, uid in enumerate(ids):
                for other in ids[i + 1:]:
                    _require(not (current[uid] == prior[other] and current[other] == prior[uid]
                                  and prior[uid] != prior[other]), 'fixture produced a crossing edge swap')
            prior = current;trace.append(_movement_record(op, ids))
        saved = encode(op);copy = decode(saved)
        _require(encode(copy) == saved, 'fixture checkpoint did not restore exactly')
        if release is not None:
            index, target = release
            for instance in (op, copy):
                instance.command(instance.entities[ids[index]].side, ids[index], 'move', target)
        continuation = []
        for _ in range(5):
            positions = {uid: op.entities[uid].pos for uid in ids}
            op.step();copy.step();_check_tick(op, initial_ore, positions)
            _require(encode(op) == encode(copy)
                     and all(op.view(side) == copy.view(side) for side in SIDES),
                     'fixture continuation changed after decode')
            continuation.append(_movement_record(op, ids))
        case = {'name': name, 'setup': 'Explicit trusted fixture with free preplaced units; no AI controller.',
                'unpaid_units': [{'id': uid, 'side': side, 'kind': kind, 'position': pos}
                                 for uid, (side, kind, pos) in zip(ids, specifications)],
                'authored_blocked_cells': sorted(blocked), 'initial_orders': goals,
                'trace': trace, 'checkpoint': {'tick': trace[-1]['tick'], 'sha256': _digest(saved),
                                             'restoration_exact': True},
                'ordinary_release_order': release, 'continuation': continuation,
                'five_continuation_steps_exact': True, 'no_overlap_or_multi_cell_move': True,
                'no_crossing_edge_swap_in_initial_trace': True, 'economy': _economy(op, initial_ore)}
        cases.append(case)
        return op, ids, case

    op, ids, case = execute('friendly_convoy',
        [('human', 'scout', (7, 6)), ('human', 'scout', (8, 6)), ('human', 'scout', (9, 6))],
        [('move', (11, 6)), ('move', (12, 6)), ('move', (13, 6))], steps=1)
    _require([case['trace'][1]['units'][uid]['position'] for uid in ids] == [(8, 6), (9, 6), (10, 6)],
             'convoy did not advance together through vacated friendly cells')
    _require(all(op.entities[uid].order is None for uid in ids), 'convoy did not reach its destinations')
    case['all_three_advanced_in_same_tick'] = True

    op, ids, case = execute('friendly_head_on_with_side_space',
        [('human', 'scout', (7, 6)), ('human', 'scout', (8, 6))],
        [('move', (10, 6)), ('move', (5, 6))], steps=5)
    _require(any(record['units'][uid]['position'][1] != 6 for record in case['trace'] for uid in ids),
             'friendly head-on pair never used a side cell')
    _require(op.entities[ids[0]].pos == (10, 6) and op.entities[ids[1]].pos == (5, 6),
             'friendly pair failed to pass using free side space')
    case['actual_sidestep_and_both_arrivals'] = True

    corridor = {(x, y) for x in range(5, 12) for y in (7, 9)} | {(5, 8), (11, 8)}
    op, ids, case = execute('one_cell_lane_head_on_must_wait',
        [('human', 'scout', (7, 8)), ('human', 'scout', (8, 8))],
        [('move', (9, 8)), ('move', (6, 8))], blocked=corridor)
    _require(all(op.entities[uid].pos == specifications for uid, specifications in zip(ids, ((7, 8), (8, 8)))),
             'impossible corridor traffic passed through another unit')
    _require(all(op.traffic_wait.get(uid) == 8 for uid in ids), 'corridor waiting age was not persisted')
    case['impossible_pass_waited_without_teleport'] = True

    op, ids, case = execute('stationary_stop_is_not_pushed_then_ordinary_move_releases',
        [('human', 'scout', (7, 8)), ('human', 'scout', (8, 8))],
        [('move', (8, 8)), ('stop', None)], blocked=corridor, release=(1, (9, 8)))
    _require(all(record['units'][ids[1]]['position'] == (8, 8) for record in case['trace']),
             'stop unit was displaced without a new order')
    _require(op.entities[ids[0]].pos == (8, 8) and op.entities[ids[1]].pos == (9, 8),
             'ordinary blocker release did not allow the waiting follower')
    case['stationary_stop_not_pushed'] = True
    case['ordinary_release_then_follower_arrival'] = True

    op, ids, case = execute('opposing_units_cannot_cross_in_lane',
        [('human', 'scout', (7, 8)), ('android', 'harvester', (8, 8))],
        [('move', (9, 8)), ('move', (6, 8))], blocked=corridor)
    _require(op.entities[ids[0]].pos == (7, 8) and op.entities[ids[1]].pos == (8, 8),
             'opposing units crossed through each other')
    enemy = next(e for e in op.view('human')['entities'] if e['id'] == ids[1])
    _require('traffic' not in enemy and 'order' not in enemy, 'foreign traffic/order leaked to public view')
    case['enemy_occupancy_not_a_friendly_dependency'] = True
    case['enemy_wait_and_order_not_projected'] = True
    return {'scope': 'Synthetic traffic isolation, distinct from the paid persistent game and ordinary matches.',
            'limitations': 'No forced displacement of stationary units; an impossible one-cell passing problem remains waiting.',
            'cases': cases}


def auto_matches():
    matches = []
    for kind in ('rocky', 'ice'):
        for seed in range(4):
            body = f'auto014-{kind}-{seed}'
            op = operation_for(body, kind, ruleset=6)
            initial_ore = sum(op.deposits.values());_require(initial_ore == 460, 'wrong v6 ore total')
            purchases, births, deliveries, capture_changes, traffic_trace = [], [], [], [], []
            produced = {side: Counter() for side in SIDES}
            original_build, original_train, original_repair, original_add = op.build, op.train, op.repair, op._add

            def build(side, building, position):
                before = op.credits[side];uid = original_build(side, building, position)
                purchases.append({'tick': op.tick, 'side': side, 'action': 'build', 'kind': building,
                                  'position': position, 'cost': before - op.credits[side]})
                return uid

            def train(side, factory, unit):
                before = op.credits[side];result = original_train(side, factory, unit)
                purchases.append({'tick': op.tick, 'side': side, 'action': 'train', 'kind': unit,
                                  'factory': factory, 'cost': before - op.credits[side]})
                return result

            def repair(side, mechanic, target):
                before = op.credits[side];result = original_repair(side, mechanic, target)
                purchases.append({'tick': op.tick, 'side': side, 'action': 'repair', 'mechanic': mechanic,
                                  'target': target, 'cost': before - op.credits[side]})
                return result

            def add(side, unit, position):
                uid = original_add(side, unit, position)
                births.append({'tick': op.tick, 'side': side, 'id': uid, 'kind': unit, 'position': position})
                if unit in UNITS:produced[side][unit] += 1
                return uid

            op.build, op.train, op.repair, op._add = build, train, repair, add
            previous_delivered = {side: 0 for side in SIDES}
            previous_capture = (dict(op.capture), op.control)
            checked_ticks = 0;max_wait = 0;waiting_unit_ticks = 0
            for _ in range(400):
                if op.winner is not None:break
                ai.apply(op, 'auto');op.android_turn()
                positions = {uid: e.pos for uid, e in op.entities.items()}
                op.step();checked = _check_tick(op, initial_ore, positions);checked_ticks += 1
                for side in SIDES:
                    amount = op.logistics_totals[side]['delivered']
                    if amount != previous_delivered[side]:
                        deliveries.append({'tick': op.tick, 'side': side,
                                           'amount': amount - previous_delivered[side], 'total': amount})
                        previous_delivered[side] = amount
                capture = (dict(op.capture), op.control)
                if capture != previous_capture:
                    capture_changes.append({'tick': op.tick, 'capture': capture[0], 'control': capture[1]})
                    previous_capture = capture
                if op.traffic_wait:
                    traffic_trace.append({'tick': op.tick, 'waiting': dict(sorted(op.traffic_wait.items())),
                                          'moved_units': checked['moved_units']})
                    max_wait = max(max_wait, max(op.traffic_wait.values()))
                    waiting_unit_ticks += len(op.traffic_wait)
            matches.append({'map_id': body, 'kind': kind, 'seed': seed, 'biome': op.biome,
                            'ruleset': 6, 'ticks': op.tick, 'winner': op.winner,
                            'diagnostic_status': 'finished' if op.winner is not None else 'tick_limit_reached',
                            'capture': dict(op.capture), 'purchases': purchases, 'actual_births': births,
                            'produced_units': {side: dict(sorted(produced[side].items())) for side in SIDES},
                            'all_four_unit_kinds_produced_by_both_sides': all(set(produced[side]) == set(UNITS) for side in SIDES),
                            'deliveries': deliveries, 'capture_changes': capture_changes,
                            'traffic': {'max_waiting_ticks': max_wait, 'waiting_unit_ticks': waiting_unit_ticks,
                                        'observed_waits': traffic_trace},
                            'invariants_checked_after_ticks': checked_ticks,
                            'final_credits': dict(op.credits), 'final': _check_tick(op, initial_ore),
                            'final_units': [{'id': e.id, 'side': e.side, 'kind': e.kind,
                                             'position': e.pos, 'hp': e.hp, 'ready_tick': e.ready,
                                             'order': e.order, 'cargo': e.cargo,
                                             'waiting_ticks': op.traffic_wait.get(e.id, 0)}
                                            for e in sorted(op.entities.values(), key=lambda entity: entity.id)
                                            if e.kind in UNITS],
                            'remaining_paid_queues': {uid: deepcopy(queue) for uid, queue in sorted(op.queues.items()) if queue},
                            'checkpoint_sha256': _digest(encode(op))})
    return {'map_set': 'Existing auto014 rocky/ice IDs, seeds 0..3; opt-in v6 layout and rules.',
            'tick_limit': 400, 'initial_ore_each': 460,
            'observations_only': 'Wrappers record successful paid actions and actual births; decisions and outcomes are unchanged.',
            'scope': 'Fixed diagnostic maps, not a balance or win-rate estimate against human players.',
            'outcomes': dict(sorted(Counter(m['winner'] or 'tick_limit_reached' for m in matches).items())),
            'checked_ticks': sum(m['invariants_checked_after_ticks'] for m in matches), 'matches': matches}


def _exchange_initial_seats(op):
    """Explicit diagnostic fixture only; no ordinary match uses this helper."""
    flip = {'human': 'android', 'android': 'human'}
    entities = {}
    for e in op.entities.values():
        e.side = flip[e.side];e.id = e.side + '-' + e.id.split('-', 1)[1];entities[e.id] = e
    op.entities = entities
    op.starts = {flip[side]: position for side, position in op.starts.items()}


def _physical_state(op):
    seats = {side: ('nw' if pos[0] < op.size // 2 else 'se') for side, pos in op.starts.items()}
    def ref(uid):
        e = op.entities[uid]
        return seats[e.side], e.kind, e.pos
    def order(value):
        if value is None:return None
        kind, target = value
        if isinstance(target, str):
            target=ref(target) if target in op.entities else ('missing_target',)
        return kind, target
    return {'entities': sorted((seats[e.side], e.kind, e.pos, e.hp, e.ready, order(e.order),
                                e.cargo, e.cargo_state, e.unload_remaining) for e in op.entities.values()),
            'queues': sorted((ref(uid), queue) for uid, queue in op.queues.items()),
            'rallies': sorted((ref(uid), pos) for uid, pos in op.rally_points.items()),
            'traffic': sorted((ref(uid), age) for uid, age in op.traffic_wait.items()),
            'refinery_queues': sorted((ref(uid), [ref(unit) for unit in queue]) for uid, queue in op.refinery_queues.items()),
            'credits': {seats[s]: n for s, n in op.credits.items()},
            'capture': {seats[s]: n for s, n in op.capture.items()},
            'logistics': {seats[s]: totals for s, totals in op.logistics_totals.items()},
            'plans': {seats[s]: plan for s, plan in op.production_plans.items()},
            'ore': sorted(op.deposits.items()), 'winner': seats.get(op.winner, op.winner)}


def deployment_diagnostic():
    cases, comparisons = [], []
    for kind in ('rocky', 'ice'):
        reference = None
        for swapped, reverse in ((False, False), (False, True), (True, False), (True, True)):
            op = operation_for(f'auto014-{kind}-0', kind, ruleset=6)
            if swapped:_exchange_initial_seats(op)
            seats = {s: ('nw' if p[0] < op.size // 2 else 'se') for s, p in op.starts.items()}
            history = [];buildings = None;rallies = None
            deliveries = {seat: [] for seat in seats.values()};previous = {s: 0 for s in SIDES}
            for _ in range(48):
                history.append(deepcopy(_physical_state(op)))
                if op.winner is not None:break
                for side in (('android', 'human') if reverse else SIDES):ai.apply_side(op, side, 'auto')
                op.step();_check_tick(op, 460)
                if op.tick == 10:
                    buildings = {s: sorted((e.kind, layout.local_key(op, s, e.pos, e.kind), e.ready)
                                           for e in op.entities.values() if e.side == s and e.kind in BUILDINGS) for s in SIDES}
                    rallies = {s: sorted(layout.local_key(op, s, pos) for uid, pos in op.rally_points.items()
                                         if op.entities[uid].side == s) for s in SIDES}
                for side in SIDES:
                    value = op.logistics_totals[side]['delivered']
                    if value != previous[side]:deliveries[seats[side]].append((op.tick, value));previous[side] = value
            history.append(deepcopy(_physical_state(op)))
            _require(buildings['human'] == buildings['android'] and rallies['human'] == rallies['android'],
                     'paid opening infrastructure or rallies are not mirrored')
            _require(deliveries['nw'] == deliveries['se'] and len(deliveries['nw']) >= 2,
                     'observed paid opening deliveries are not paired')
            if reference is None:reference = history
            differing = next((tick for tick, pair in enumerate(zip(reference, history)) if pair[0] != pair[1]), None)
            _require(differing is None or differing > 20, 'side names or controller order changed the first 21 opening states')
            case = {'map_id': f'auto014-{kind}-0', 'exchanged_initial_owners_and_id_prefixes': swapped,
                    'reverse_controller_order': reverse, 'observed_until_tick': op.tick,
                    'first_21_states_match_physical_reference': True,
                    'entire_observed_trace_matches_reference': differing is None and len(reference) == len(history),
                    'first_difference_tick': differing, 'mirrored_buildings': buildings,
                    'mirrored_rallies': rallies, 'deliveries_by_physical_seat': deliveries,
                    'physical_trace_sha256': _digest(json.dumps(history, sort_keys=True, separators=(',', ':')))}
            cases.append(case)
            comparisons.append({'map_id': case['map_id'], 'swapped': swapped, 'reverse': reverse,
                                'first_difference_tick': differing})
    return {'scope': 'Two maps with four bounded 48-tick variants each; ownership exchange is an explicit fixture.',
            'normalization': 'Compare physical seat, positions, hp, readiness, orders, economy, queues and waits; omit identifier spelling/serial.',
            'claim_boundary': 'Paired opening observations do not prove full rotational equivariance, late-game balance or player win rates.',
            'cases': cases, 'comparisons': comparisons}


def legacy_019_verification():
    from tools.rts_base_demo import run as run_019
    old = run_019()
    raw = (json.dumps(old, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()
    digest = hashlib.sha256(raw).hexdigest()
    _require(len(raw) == 356281 and digest == 'e3c02d4a4ef77076a15b487d8b61efa1a4cfd9c3f5f3f0c2cd264bf0d4c40789',
             'published complete cycle019 scenario report changed')
    return {'scenario': 'Unchanged tools.rts_base_demo.run(), including its complete 018 regression.',
            'bytes': len(raw), 'sha256': digest, 'matches_published_019_report': True,
            'legacy_018_verification': old['legacy_018_scenario_verification'],
            'v5_reference_matches': [{'map_id': m['map_id'], 'ticks': m['ticks'], 'winner': m['winner']}
                                     for m in old['full_auto_reference_matches']['matches']]}


def run():
    return {'cycle': 20, 'ruleset': 6, 'report_version': 1,
            'scope': 'Reference-lab evidence. Paid play, free-unit fixtures and deployment experiments are explicitly separate.',
            'ordinary_persistent_traffic_walkthrough': persistent_walkthrough(),
            'isolated_traffic_fixtures': movement_fixtures(),
            'ordinary_auto_matches': auto_matches(),
            'bounded_deployment_diagnostic': deployment_diagnostic(),
            'legacy_019_scenario_verification': legacy_019_verification()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Create a new JSON file; refuse an existing path')
    args = parser.parse_args()
    if args.output is not None and args.output.exists():parser.error(f'output already exists: {args.output}')
    report = json.dumps(run(), ensure_ascii=False, indent=2, sort_keys=True) + '\n'
    if args.output is None:print(report, end='')
    else:
        try:
            with args.output.open('x', encoding='utf-8') as output:output.write(report)
        except OSError as error:parser.error(f'cannot create output: {error}')


if __name__ == '__main__':main()
